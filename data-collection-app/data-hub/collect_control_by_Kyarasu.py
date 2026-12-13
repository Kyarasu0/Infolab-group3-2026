"""作業開始・終了のボタンで、collect.py の計測を始める・止める(Kyarasu が追加。人のコードからは、ここを呼ぶだけ)

  start_collect_by_Kyarasu(user_id) : collect.py start --name <利用者ID>(裏で起動)+ 窓の送信を始める
  stop_collect_by_Kyarasu(user_id)  : collect.py stop(途中の窓を保存)→ 最後の窓を送って、送信を止める
作業開始・休憩からの再開で start、休憩・作業終了で stop を呼ぶ(休憩は、止めて、再開で始め直す)。

COLLECT_AUTOSTART=1 のときだけ動く(センサのないPCで、アンケートだけ試すときは、何もしない)。
collect.py start は、静止5秒+タイピング30秒の準備(キャリブレーション)をする。作業開始のあと、その間は、
MacBook に触れず、合図のあと30秒、普段どおりに文章を打つ必要がある。
環境変数: COLLECT_DIR(collect.py のフォルダ)、COLLECT_COMMAND(起動の命令。既定は python collect.py)、COLLECT_MAC(機種名)
"""

import json  # 追加理由(林): 計測の状態ファイルを読むため
import os
import shlex
import signal  # 追加理由(林): 準備の途中の collect.py start を止めるため
import subprocess
import threading
from pathlib import Path
from typing import Optional

import windows_sender_by_Kyarasu as sender
import calibration   # 追加理由(林): 計測の準備の合図(触れない・30秒打つ)を、アンケートの画面に出すため

COLLECT_DIR = Path(os.environ.get("COLLECT_DIR", Path(__file__).resolve().parents[1] / "collect"))
# センシングアプリ(sensing_application/)の場所。センサは同時に1つのプログラムしか読めないので、計測の前に止める
SENSING_DIR = Path(os.environ.get("SENSING_DIR", Path(__file__).resolve().parents[2] / "sensing_application"))


def _enabled() -> bool:
    return os.getenv("COLLECT_AUTOSTART", "0") == "1"


def _command(*args: str) -> list:
    # collect.py は、ラズパイの python3(numpy・smbus2 入り)で動かす。data-hub の仮想環境の python ではない
    base = shlex.split(os.getenv("COLLECT_COMMAND", "")) or ["python3", "collect.py"]
    return [*base, *args]


_stopping: dict = {}                                          # 止めている最中のスレッド(休憩のあとの再開が、早すぎたときのため)
_starting: dict = {}                                          # 追加理由(林): 準備(約40秒)の途中の collect.py start。途中で作業終了したとき、止めるため


def _collect_pid() -> Optional[int]:
    """追加理由(林): 裏で動いている計測(collect.py run)のプロセス番号。動いていなければ None"""
    try:
        pid = json.loads((COLLECT_DIR / ".collect_state.json").read_text(encoding="utf-8")).get("pid")
        os.kill(pid, 0)
        return pid
    except (OSError, ValueError, TypeError, AttributeError):
        return None


def _make_sure_stopped(user_id: str) -> None:
    """追加理由(林): 前の計測が残っていたら、止まるまで待つ(残っていると、新しい準備をせずに「すでに計測中」で終わるため)"""
    for _ in range(3):
        if _collect_pid() is None:
            return
        print(f"[collect] {user_id}: 前の計測が残っていたので、止めます", flush=True)
        subprocess.run(_command("stop"), cwd=COLLECT_DIR, stdin=subprocess.DEVNULL, capture_output=True, timeout=60)


def _stop_sensing_app() -> None:
    """センシングアプリが、センサを読んでいたら、止める(動いていなければ、何も起きない)"""
    script = SENSING_DIR / "stop.sh"
    if script.is_file():
        subprocess.run(["bash", str(script)], capture_output=True, timeout=30, stdin=subprocess.DEVNULL)


def _start(user_id: str) -> None:
    pending = _stopping.get(user_id)
    if pending and pending.is_alive():                        # 止まるのを待ってから、始める
        pending.join(timeout=70)
    try:
        _stop_sensing_app()                                   # 追加理由: センサの取り合いで、どちらのデータも壊れないようにするため
        _make_sure_stopped(user_id)                           # 追加理由(林): 前の計測が止まりきっていないと、準備が飛ばされるため
        COLLECT_DIR.mkdir(parents=True, exist_ok=True)
        log_path = COLLECT_DIR / "start_by_Kyarasu.log"
        offset = log_path.stat().st_size if log_path.exists() else 0   # 追加理由(林): 今回の起動で書かれた分だけを読むため
        log = open(log_path, "a", encoding="utf-8")
        proc = subprocess.Popen(_command("start", "--name", user_id, "--mac", os.getenv("COLLECT_MAC", ""),
                                         "--sensor", os.getenv("COLLECT_SENSOR", "adxl345").strip().lower() or "adxl345"),   # 追加理由(林): ラズパイごとのセンサ(adxl345 / adxl355)で測るため
                                cwd=COLLECT_DIR,
                                stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True,
                                env={**os.environ, "PYTHONUNBUFFERED": "1"})   # 追加理由(林): 合図の行が、すぐログに出るようにするため
        _starting[user_id] = proc                                           # 追加理由(林): 準備の途中で止めるときのため
        calibration.watch(user_id, log_path, offset, proc)                  # 追加理由(林): ログから準備の段階を読み取って、画面に出すため
        sender.start_sender_by_Kyarasu(user_id)
        print(f"[collect] {user_id}: 計測を始めました(準備に約40秒かかります)", flush=True)
    except Exception as error:                                # 計測が始められなくても、アンケートの動作は止めない
        print(f"[collect] {user_id}: 計測を始められませんでした: {error}", flush=True)
        calibration.mark_error(user_id, f"計測を始められませんでした: {error}")   # 追加理由(林): 画面にも知らせるため


def start_collect_by_Kyarasu(user_id: str) -> bool:
    """計測を始める(作業の開始と、休憩からの再開で使う。すぐ返る)"""
    if not _enabled():
        return False
    calibration.mark_preparing(user_id)   # 追加理由(林): 前回の準備の結果が、画面に残らないようにするため
    threading.Thread(target=_start, args=(user_id,), daemon=True, name=f"start-{user_id}").start()
    return True


def _stop(user_id: str) -> None:
    starting = _starting.pop(user_id, None)                   # 追加理由(林): 準備の途中なら、準備ごと止める(止めないと、あとで計測が勝手に始まるため)
    if starting is not None and starting.poll() is None:
        try:
            os.killpg(starting.pid, signal.SIGTERM)
            starting.wait(timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            pass
        calibration.mark_error(user_id, "準備の途中で止めました")
    try:
        subprocess.run(_command("stop"), cwd=COLLECT_DIR, stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
    except Exception as error:
        print(f"[collect] {user_id}: 計測を止められませんでした: {error}", flush=True)
    sender.stop_sender_by_Kyarasu(user_id)
    print(f"[collect] {user_id}: 計測を止めました", flush=True)


def stop_collect_by_Kyarasu(user_id: str) -> bool:
    """計測を止める(止まるのを待たずに、すぐ返る)"""
    if not _enabled():
        return False
    thread = threading.Thread(target=_stop, args=(user_id,), daemon=True, name=f"stop-{user_id}")
    _stopping[user_id] = thread
    thread.start()
    return True

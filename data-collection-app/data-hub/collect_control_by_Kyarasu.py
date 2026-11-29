"""作業開始・終了のボタンで、collect.py の計測を始める・止める(Kyarasu が追加。人のコードからは、ここを呼ぶだけ)

  start_collect_by_Kyarasu(user_id) : collect.py start --name <利用者ID>(裏で起動)+ 窓の送信を始める
  stop_collect_by_Kyarasu(user_id)  : collect.py stop(途中の窓を保存)→ 最後の窓を送って、送信を止める
作業開始・休憩からの再開で start、休憩・作業終了で stop を呼ぶ(休憩は、止めて、再開で始め直す)。

COLLECT_AUTOSTART=1 のときだけ動く(センサのないPCで、アンケートだけ試すときは、何もしない)。
collect.py start は、静止5秒+タイピング30秒の準備(キャリブレーション)をする。作業開始のあと、その間は、
MacBook に触れず、合図のあと30秒、普段どおりに文章を打つ必要がある。
環境変数: COLLECT_DIR(collect.py のフォルダ)、COLLECT_COMMAND(起動の命令。既定は python collect.py)、COLLECT_MAC(機種名)
"""

import os
import shlex
import subprocess
import threading
from pathlib import Path

import windows_sender_by_Kyarasu as sender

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
        COLLECT_DIR.mkdir(parents=True, exist_ok=True)
        log = open(COLLECT_DIR / "start_by_Kyarasu.log", "a", encoding="utf-8")
        subprocess.Popen(_command("start", "--name", user_id, "--mac", os.getenv("COLLECT_MAC", "")), cwd=COLLECT_DIR,
                         stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
        sender.start_sender_by_Kyarasu(user_id)
        print(f"[collect] {user_id}: 計測を始めました(準備に約40秒かかります)", flush=True)
    except Exception as error:                                # 計測が始められなくても、アンケートの動作は止めない
        print(f"[collect] {user_id}: 計測を始められませんでした: {error}", flush=True)


def start_collect_by_Kyarasu(user_id: str) -> bool:
    """計測を始める(作業の開始と、休憩からの再開で使う。すぐ返る)"""
    if not _enabled():
        return False
    threading.Thread(target=_start, args=(user_id,), daemon=True, name=f"start-{user_id}").start()
    return True


def _stop(user_id: str) -> None:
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

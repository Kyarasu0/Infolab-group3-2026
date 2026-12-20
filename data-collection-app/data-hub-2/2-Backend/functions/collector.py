"""作業のスタート・終わりで、collect-3(既定。COLLECT_DIR で変えられる)の計測を始める・止める(data-hub/collect_control_by_Kyarasu.py と同じ動き)

  start(session_id, collect_name, data_dir, environment_id): collect-2 の collect.py start --name <名前> --data-dir <保存先>(裏で起動)し、準備のログを見張る。
                                            環境を選んでいたら、準備の結果を、その環境に残す。その環境に基準があれば、--reference で渡し、
                                            静止の短い確認が基準に近いときは、30秒のタイピングを省く(use_reference=False なら、省かない)
  stop(session_id, collect_name)            : collect.py stop(途中の窓を保存)

COLLECT_AUTOSTART=1 のときだけ動く(センサのない PC では、何もしない。フォームの動作だけ試せる)。
collect-2 は、collect と同じ5分の窓の計測で、保存先を指定できる。保存先は、フォームごとの ml/data/<フォルダ>/。
collect.py start は、静止5秒+タイピング30秒の準備(ノイズ設定)をする(約40秒)。その間の合図は、calibration_status から画面に出す。
環境変数: COLLECT_DIR(collect.py のフォルダ)、COLLECT_COMMAND(起動の命令。既定は python3 collect.py)、COLLECT_MAC(機種名)、
COLLECT_SENSOR(使うセンサ。adxl345 / adxl355。既定 adxl345。collect.py start --sensor に渡す)
"""
import json
import os
import shlex
import signal
import subprocess
import threading
import time
from typing import Optional

from functions import backend_settings, calibration_status, database, environment_service

LOG_FILE_NAME = "start_by_data_hub_2.log"
_stopping: dict = {}      # 名前 -> 止めている最中のスレッド(止まりきる前に、始め直さないため)
_starting: dict = {}      # 作業の番号 -> 準備(約40秒)の途中の collect.py start(途中で止めるとき、止める)


def enabled() -> bool:
    return backend_settings.collect_enabled()


def command(*args: str) -> list:
    # collect.py は、ラズパイの python3(numpy・smbus2 入り)で動かす。このバックエンドの仮想環境の python ではない
    base = shlex.split(os.getenv("COLLECT_COMMAND", "")) or ["python3", "collect.py"]
    return [*base, *args]


def _running_pid(folder) -> Optional[int]:
    """そのフォルダの collect が、裏で動いているときの、プロセス番号。動いていなければ None"""
    try:
        pid = json.loads((folder / ".collect_state.json").read_text(encoding="utf-8")).get("pid")
        os.kill(pid, 0)
        return pid
    except (OSError, ValueError, TypeError, AttributeError):
        return None


def _collect_pid() -> Optional[int]:
    """裏で動いている collect-2 の計測のプロセス番号。動いていなければ None"""
    return _running_pid(backend_settings.COLLECT_DIR)


def collect1_running() -> bool:
    """data-hub が使う collect(窓を重ねない版)が、動いているか(センサは、同時に1つだけしか読めない)"""
    return enabled() and _running_pid(backend_settings.COLLECT1_DIR) is not None


def _make_sure_stopped() -> None:
    """前の計測が残っていたら、止まるまで待つ(残っていると、新しい準備をせずに「すでに計測中」で終わるため)"""
    for _ in range(3):
        if _collect_pid() is None:
            return
        subprocess.run(command("stop"), cwd=backend_settings.COLLECT_DIR, stdin=subprocess.DEVNULL, capture_output=True, timeout=60)


def _stop_sensing_app() -> None:
    """センシングアプリが、センサを読んでいたら、止める(動いていなければ、何も起きない)"""
    script = backend_settings.SENSING_DIR / "stop.sh"
    if script.is_file():
        subprocess.run(["bash", str(script)], capture_output=True, timeout=30, stdin=subprocess.DEVNULL)


def _save_calibration(session_id: int, environment_id: int, phase: str, started_at: float) -> None:
    """準備が終わったら、その結果(collect.py が書いた状態ファイルの calibration)を、選んだ環境に残す"""
    if phase not in ("ok", "low"):
        return
    state_file = backend_settings.COLLECT_DIR / ".collect_state.json"
    for _ in range(30):                                       # 状態ファイルは、準備のログの少しあとに書かれる(今回の起動のものを待つ)
        try:
            if state_file.stat().st_mtime >= started_at:
                calibration = json.loads(state_file.read_text(encoding="utf-8"))["calibration"]
                break
        except (OSError, ValueError, KeyError):
            pass
        time.sleep(0.5)
    else:
        return
    with database.connect() as conn:
        environment_service.add_calibration(conn, environment_id, session_id, calibration)


REFERENCE_FILE = "environment_reference.json"


def _reference_args(environment_id: Optional[int], use_reference: bool) -> list:
    """環境の基準ができていれば、collect.py start に渡す引数(--reference <ファイル>)。基準を使わないとき・無いときは、空
    閾値を決めた環境(tuned)は、準備をやり直すときも、その閾値を使う(タイピングの準備はしない)"""
    if environment_id is None:
        return []
    with database.connect() as conn:
        reference = environment_service.get_reference(conn, environment_id)
    if reference is None or not (use_reference or reference.get("tuned")):
        return []
    path = backend_settings.COLLECT_DIR / REFERENCE_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(reference, ensure_ascii=False), encoding="utf-8")
    return ["--reference", str(path)]


def _start(session_id: int, collect_name: str, data_dir, environment_id: Optional[int] = None, use_reference: bool = True, tuning: bool = False) -> None:
    pending = _stopping.get(collect_name)
    if pending and pending.is_alive():                        # 止まるのを待ってから、始める
        pending.join(timeout=70)
    sensor = backend_settings.collect_sensor()
    if sensor not in backend_settings.SENSORS:                # 間違った値のまま測ると、別のセンサの設定で読んでしまう
        calibration_status.mark_error(session_id, f"COLLECT_SENSOR の値が違います: {sensor}(adxl345 か adxl355)")
        return
    try:
        _stop_sensing_app()                                   # センサの取り合いで、どちらのデータも壊れないようにする
        _make_sure_stopped()
        backend_settings.COLLECT_DIR.mkdir(parents=True, exist_ok=True)
        log_path = backend_settings.COLLECT_DIR / LOG_FILE_NAME
        offset = log_path.stat().st_size if log_path.exists() else 0       # 今回の起動で書かれた分だけを読む
        log = open(log_path, "a", encoding="utf-8")
        process = subprocess.Popen(
            command("start", "--name", collect_name, "--mac", os.getenv("COLLECT_MAC", ""), "--data-dir", str(data_dir),
                     "--sensor", sensor, *(["--tuning"] if tuning else _reference_args(environment_id, use_reference))), cwd=backend_settings.COLLECT_DIR,
            stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True,
            env={**os.environ, "PYTHONUNBUFFERED": "1"})         # 合図の行が、すぐログに出るようにする
        _starting[session_id] = process
        started_at = time.time()
        on_done = None if environment_id is None or tuning else (lambda phase: _save_calibration(session_id, environment_id, phase, started_at))
        calibration_status.watch(session_id, log_path, offset, process, on_done)
    except Exception as error:                                # 計測が始められなくても、フォームの動作は止めない
        calibration_status.mark_error(session_id, f"計測を始められませんでした: {error}")


def start(session_id: int, collect_name: str, data_dir, environment_id: Optional[int] = None, use_reference: bool = True, tuning: bool = False) -> bool:
    """計測を始める(すぐ返る。準備の進み具合は calibration_status で読む)。環境の基準があれば、30秒のタイピングを省く(use_reference=False なら、必ず準備する)
    tuning=True: 閾値決めの寿司打(静止5秒だけ測り、タイピングの準備はしない。閾値は、あとで生データから探す)"""
    if not enabled():
        return False
    calibration_status.mark_preparing(session_id)             # 前回の準備の結果が、画面に残らないようにする
    threading.Thread(target=_start, args=(session_id, collect_name, data_dir, environment_id, use_reference, tuning), daemon=True, name=f"collect-start-{session_id}").start()
    return True


def _stop(session_id: int, collect_name: str) -> None:
    starting = _starting.pop(session_id, None)                # 準備の途中なら、準備ごと止める(止めないと、あとで計測が勝手に始まる)
    if starting is not None and starting.poll() is None:
        try:
            os.killpg(starting.pid, signal.SIGTERM)
            starting.wait(timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            pass
        calibration_status.mark_error(session_id, "準備の途中で止めました")
    try:
        subprocess.run(command("stop"), cwd=backend_settings.COLLECT_DIR, stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
    except Exception as error:
        print(f"[collect] {collect_name}: 計測を止められませんでした: {error}", flush=True)


def stop(session_id: int, collect_name: str) -> bool:
    """計測を止める(止まるのを待たずに、すぐ返る)"""
    if not enabled():
        return False
    thread = threading.Thread(target=_stop, args=(session_id, collect_name), daemon=True, name=f"collect-stop-{session_id}")
    _stopping[collect_name] = thread
    thread.start()
    return True

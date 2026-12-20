"""寿司打などの記録を、全体用ML(Jetson)へ送る: 記録したら、そのフォームの保存先(ml/data/<フォルダ>/)を、rsync で送り先に同期する

送り先は、起動のときに環境変数 DATA_HUB2_SYNC_TO で決める(例: infolab-group3@10.1.128.93:~/data-collection-app/ml/data)。省略すると、送らない。
  - 記録のたび: そのフォームのフォルダを、裏で送る(画面は待たない)
  - 起動したとき: 記録のある全部のフォームのフォルダを、1度送る(止まっていた間や、送れなかった分も、これで届く)
  - 送れなかったフォルダは、覚えておいて、RETRY_SEC ごとに送り直す
rsync は、足りない・変わったファイルだけを送る(何度送っても、重ならない)。送り先のファイルは消さない。
ssh はパスワードを聞けないので(BatchMode)、ラズパイから送り先へ、鍵で入れるようにしておく(ssh-copy-id)。
閾値決めの寿司打(_tuning)は、送らない。
"""
import subprocess
import threading
import time
from datetime import datetime
from typing import Optional

from functions import backend_settings, form_service

RETRY_SEC = 300
TIMEOUT_SEC = 600
SSH = "ssh -o BatchMode=yes -o ConnectTimeout=10 -o StrictHostKeyChecking=accept-new"

_lock = threading.Lock()
_pending: set = set()                 # 送る(送り直す)フォルダ
_running = threading.Event()          # 送っている最中
_wake = threading.Event()
_thread: Optional[threading.Thread] = None
_last: dict = {"ok_at": None, "error": None, "error_at": None, "sent": {}}


def enabled() -> bool:
    return bool(backend_settings.sync_target())


def request(data_folder: Optional[str]) -> None:
    """そのフォルダを送る(すぐ返る)。送り先が無いとき・閾値決めのフォルダは、何もしない"""
    if not enabled() or not data_folder or data_folder == form_service.TUNING_FOLDER:
        return
    with _lock:
        _pending.add(data_folder)
    _ensure_thread()
    _wake.set()


def request_all(conn) -> None:
    """記録のある全部のフォームのフォルダを送る(起動のとき)"""
    for row in conn.execute("SELECT DISTINCT f.data_folder FROM forms f JOIN sessions s ON s.form_id = f.id WHERE s.status = 'done'"):
        request(row["data_folder"])


def _rsync(data_folder: str) -> Optional[str]:
    """1つのフォルダを送る。送れたら None、送れなければ理由"""
    source = backend_settings.ML_DATA_DIR / data_folder
    if not source.is_dir():
        return None                                  # まだ計測データが無い(送るものが無い)
    target = f"{backend_settings.sync_target().rstrip('/')}/{data_folder}/"
    try:
        done = subprocess.run(["rsync", "-a", "--partial", "-e", SSH, f"{source}/", target], stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=TIMEOUT_SEC)
    except (OSError, subprocess.TimeoutExpired) as error:
        return str(error)
    return None if done.returncode == 0 else (done.stderr or done.stdout).strip()[-300:] or f"rsync の終了コード {done.returncode}"


def _loop() -> None:
    while True:
        _wake.wait(timeout=RETRY_SEC)
        _wake.clear()
        with _lock:
            folders = sorted(_pending)
        for folder in folders:
            _running.set()
            error = _rsync(folder)
            now = datetime.now().astimezone().isoformat(timespec="seconds")
            with _lock:
                if error is None:
                    _pending.discard(folder)
                    _last.update(ok_at=now)
                    _last["sent"][folder] = now
                else:
                    _last.update(error=f"{folder}: {error}", error_at=now)
                    print(f"[sync] {folder} を送れませんでした(あとで送り直します): {error}", flush=True)
        _running.clear()


def _ensure_thread() -> None:
    global _thread
    with _lock:
        if _thread is None or not _thread.is_alive():
            _thread = threading.Thread(target=_loop, daemon=True, name="sync-to-global")
            _thread.start()


def wait_idle(timeout: float = 30) -> bool:
    """送るものが無くなるまで待つ(テスト用)"""
    end = time.time() + timeout
    while time.time() < end:
        with _lock:
            idle = not _pending and not _running.is_set() and not _wake.is_set()
        if idle:
            return True
        time.sleep(0.05)
    return False


def status() -> dict:
    with _lock:
        return {"enabled": enabled(), "target": backend_settings.sync_target() or None, "pending": sorted(_pending),
                "last_ok_at": _last["ok_at"], "last_error": _last["error"], "last_error_at": _last["error_at"], "sent": dict(_last["sent"])}

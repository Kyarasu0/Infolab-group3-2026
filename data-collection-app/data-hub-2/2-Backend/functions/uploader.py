"""計測のファイルを、全体用MLへ送る(data-hub が、窓と答えを送るのと同じ考え方)

送るもの: ml/data/<フォームの保存先>/ の中の、sessions.json・windows.csv・events.csv・meta.json・log.txt・raw/*.npz など。
送り先: {ML_GLOBAL_URL}/api/ingest/file?path=<フォームの保存先>/...(PUT。中身は、ファイルそのまま)

collect-2(センサを読む計測)を、邪魔しないための決まり:
  1. collect-2 の側は、何も変えない。ここは、ファイルを「読むだけ」で、書き換えない
  2. 作業が「計測中」のあいだは、1つも送らない(センサの読み取りの時刻を、通信で乱さないため)。計測が終わってから、送る
  3. 最後に書き換えてから UPLOAD_SETTLE_SEC(既定30秒)経っていないファイルは、送らない(書いている途中のものを、送らない)
  4. 送れなかったら、そこで止める。「送った」と覚えないので、次の見回りで、もう一度送る
"""
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable, Optional

from functions import backend_settings, database

SEND_SUFFIXES = {".json", ".csv", ".npz", ".txt"}
TIMEOUT_SEC = 30


def send_file(base_url: str, relative: str, data: bytes) -> None:
    """1つのファイルを、全体用MLへ送る(失敗したら、例外)"""
    url = f"{base_url}/api/ingest/file?path={urllib.parse.quote(relative)}"
    request = urllib.request.Request(url, data=data, method="PUT", headers={"Content-Type": "application/octet-stream"})
    with urllib.request.urlopen(request, timeout=TIMEOUT_SEC) as response:
        response.read()


class Uploader:
    def __init__(self, base_url: str, interval_sec: float = 60, sender: Optional[Callable] = None):
        self.base_url, self.interval_sec = base_url.rstrip("/"), interval_sec
        self.sender = sender or (lambda relative, data: send_file(self.base_url, relative, data))
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.last_error: Optional[str] = None

    # ---------------- 起動と停止 ----------------
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="data-hub-2-uploader", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)

    def _loop(self) -> None:
        while not self._stop.wait(self.interval_sec):
            try:
                self.upload_once()
            except Exception as error:      # 見回りが、途中で止まらないように
                self.last_error = str(error)
                print(f"[upload] 見回りに失敗しました: {error}", flush=True)

    # ---------------- 1回の見回り ----------------
    def upload_once(self) -> int:
        """まだ送っていない(または、変わった)ファイルを送る。送れた数を返す(計測中は 0 で、何もしない)"""
        # 1. 計測中なら、何もしない
        if self._measuring():
            return 0
        state = self._load_state()
        sent = 0
        for relative, path in self._candidates():
            # 2. 計測が始まったら、そこで止める(1つ送るごとに見る)
            if self._measuring():
                break
            # 3. 前に送ったときから、大きさも時刻も変わっていなければ、送らない
            stat = path.stat()
            signature = [stat.st_size, stat.st_mtime_ns]
            if state.get(relative) == signature:
                continue
            # 4. 送る。失敗したら、「送った」と覚えずに、ここで止める(次の見回りで、もう一度)
            try:
                self.sender(relative, path.read_bytes())
            except (urllib.error.URLError, OSError, ValueError) as error:
                self.last_error = f"{relative}: {error}"
                print(f"[upload] 送れませんでした({relative}): {error}", flush=True)
                break
            state[relative] = signature
            self._save_state(state)
            self.last_error = None
            sent += 1
        if sent:
            print(f"[upload] {sent} 個のファイルを送りました", flush=True)
        return sent

    # ---------------- 部品 ----------------
    def _measuring(self) -> bool:
        """計測中(センサを読んでいる)の作業があるか"""
        with database.connect() as conn:
            return conn.execute("SELECT 1 FROM sessions WHERE status = 'measuring' LIMIT 1").fetchone() is not None

    def _folders(self) -> list:
        with database.connect() as conn:
            return [row["data_folder"] for row in conn.execute("SELECT data_folder FROM forms ORDER BY id")]

    def _candidates(self) -> list:
        """送る候補(フォームの保存先の中のファイル)。計測のファイルを先に、sessions.json を最後に送る"""
        root = Path(backend_settings.ML_DATA_DIR)
        now = time.time()
        found = []
        for folder in self._folders():
            for path in sorted((root / folder).rglob("*")):
                relative = path.relative_to(root)
                if (not path.is_file() or path.suffix.lower() not in SEND_SUFFIXES
                        or any(part.startswith(".") for part in relative.parts)):
                    continue
                if now - path.stat().st_mtime < backend_settings.UPLOAD_SETTLE_SEC:
                    continue
                found.append((relative.as_posix(), path))
        return sorted(found, key=lambda item: (Path(item[0]).name == "sessions.json", item[0]))

    def _load_state(self) -> dict:
        try:
            return json.loads(backend_settings.upload_state_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _save_state(self, state: dict) -> None:
        path = backend_settings.upload_state_path()
        temporary = path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
        os.replace(temporary, path)

"""シナリオの「データセット」(ml/data/ からの相対パス)で指定した .db を、学習のために読む

  ファイル: その .db だけを読む
  フォルダ: 中の .db(ユーザーごと)を、まとめて読む。作業の番号(session_id)は、ユーザー間で重なるので、
            全体用への送信と同じ「crc32(利用者ID) × 1,000,000 + 元の番号」にして、重ならないようにする
元のファイルは、書き換えない(コピーしたものを読む)。
"""
import json
import sqlite3
import tempfile
from contextlib import contextmanager
from pathlib import Path

from functions import backend_settings, data_store
from functions.global_forwarder import global_session_id


def resolve_dataset(spec: str) -> list:
    """データセットの指定から、読む .db のファイルの並びを返す(無い・data/ の外を指す、なら ValueError)"""
    root = backend_settings.DATA_DIR.resolve()
    target = (root / spec).resolve()
    if root != target and root not in target.parents:
        raise ValueError(f"データセットは、{root} の中を指定してください: {spec}")
    if target.is_file():
        return [target]
    if target.is_dir():
        files = sorted(target.glob("*.db"))
        if files:
            return files
        raise ValueError(f"データセットのフォルダに、.db がありません: {spec}")
    raise ValueError(f"データセットが見つかりません: {spec}(置き場所: {root})")


@contextmanager
def use_dataset(spec: str):
    """このブロックの間、データセットの .db を読む"""
    files = resolve_dataset(spec)
    with tempfile.TemporaryDirectory() as folder:
        merged = Path(folder) / "dataset.db"
        _merge(files, merged)
        with data_store.read_from(merged):
            yield files


def _merge(files: list, destination: Path) -> None:
    remap = len(files) > 1
    with data_store.read_from(destination), data_store._connect() as out:
        for file in files:
            source = sqlite3.connect(f"file:{file}?mode=ro", uri=True)
            try:
                sessions = {}                                     # 元の作業の番号 → 読み込み後の番号
                for row in source.execute("SELECT session_id, user_id, task_type, started_at_ms, ended_at_ms, status, end_reason, updated_at FROM sessions"):
                    new_id = global_session_id(row[1], row[0]) if remap else row[0]
                    sessions[row[0]] = new_id
                    out.execute("INSERT OR REPLACE INTO sessions VALUES (?,?,?,?,?,?,?,?)", (new_id, *row[1:]))
                for row in source.execute("SELECT session_id, phase, answered_at_ms, fatigue, stress, extras_json FROM answers"):
                    if row[0] in sessions:
                        out.execute("INSERT OR IGNORE INTO answers VALUES (?,?,?,?,?,?)", (sessions[row[0]], *row[1:]))
                for row in source.execute("SELECT user_id, window_start, window_end, values_json, received_at FROM windows"):
                    out.execute("INSERT OR IGNORE INTO windows VALUES (?,?,?,?,?)", row)
            finally:
                source.close()

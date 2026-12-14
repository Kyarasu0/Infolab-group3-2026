"""記録1件の「打鍵の検出数」: 答え(寿司打などが言った打鍵数)と、計測(センサ)が検出した打鍵数を並べる

答え  : 記録の答えのうち、数値で単位が「回」の項目(例: 正しく打ったキーの数・ミスタイプ数)と、その合計
計測  : collect-2 が書いた events.csv(ml/data/<フォルダ>/<利用者>/<日付>/)のうち、この作業の時間に入る振動
        kept=1 を「打鍵として残した数」、kept=0 を「弾いた数」とする(弾いた数の理由は removed_by)。残した数 + 弾いた数 = 検出した振動の総数
"""
import csv
import sqlite3
from collections import Counter
from datetime import datetime, timedelta

from functions import backend_settings, session_service
from functions.errors import NotFound

COUNT_UNIT = "回"                     # 答えの打鍵数に数える項目の単位
END_MARGIN = timedelta(seconds=5)     # 作業終わりの直後に書かれる、最後の振動も入れる


def _to_time(text: str) -> datetime:
    """時刻の文字列を、タイムゾーンつきにする(付いていなければ、この PC の時刻とみなす)"""
    time = datetime.fromisoformat(text)
    return time if time.tzinfo else time.astimezone()


def _answer_detection(record: dict) -> dict:
    items = [{"name": item["name"], "value": item["value"], "unit": item["unit"]}
             for item in record["values"] if item["kind"] == "number" and item["unit"] == COUNT_UNIT]
    return {"items": items, "total": sum(item["value"] for item in items) if items else None}


def _event_rows(record: dict, started: datetime, ended: datetime) -> list:
    """この作業の時間に入る振動の行(events.csv が無ければ、空)"""
    dates = {started.astimezone().date(), ended.astimezone().date()}
    rows = []
    for date in sorted(dates):
        path = backend_settings.ML_DATA_DIR / record["data_folder"] / record["user_id"] / date.isoformat() / "events.csv"
        if not path.exists():
            continue
        with path.open(encoding="utf-8", newline="") as file:
            rows += [row for row in csv.DictReader(file) if started <= _to_time(row["time"]) <= ended + END_MARGIN]
    return rows


def _sensor_detection(record: dict) -> dict:
    rows = _event_rows(record, _to_time(record["started_at"]), _to_time(record["ended_at"]))
    if not rows:
        return {"available": False, "kept": None, "removed": None, "total": None, "removed_by": {}}
    kept = sum(row["kept"] == "1" for row in rows)
    reasons = Counter(reason for row in rows if row["kept"] != "1" for reason in row["removed_by"].split(";") if reason)
    return {"available": True, "kept": kept, "removed": len(rows) - kept, "total": len(rows), "removed_by": dict(reasons)}


def get_detection(conn: sqlite3.Connection, session_id: int) -> dict:
    """記録(答えまで終えた作業)の、答えの打鍵数と、計測の打鍵数"""
    record = session_service.get_record(conn, session_id)
    return {"session_id": session_id, "answer": _answer_detection(record), "sensor": _sensor_detection(record)}

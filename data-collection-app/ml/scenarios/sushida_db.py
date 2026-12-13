"""仕分けた寿司打のフォルダ(normal/ abnormal/)を、ml が読める .db(ml.db と同じ表)にする

ml の学習(画面の「学習」)は、シナリオの「データセット」の .db から、窓と答えを読んで、学習する材料を選ぶ。
寿司打の記録は、1記録 = 1作業として入れる:
  作業      : 記録の窓の開始〜終了(窓の開始が、作業に入るように、時刻を窓に合わせる)
  開始の答え: 疲労1・ストレス1(寿司打には、開始時のアンケートが無いので、「通常」とみなす)
  終了の答え: 終了後アンケートの疲労・ストレス(records.csv の値)
  窓        : windows.csv の1行
シナリオの「高いとみなす点: 4」と組み合わせると、仕分けた記録のうち、疲労かストレスが4以上のものは「異常」、それ以外は「通常」の窓になる(通常と異常の間の点数の記録は、仕分けの段階で除かれている)。
"""
import csv
import json
import sqlite3
from datetime import datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE windows (user_id TEXT NOT NULL, window_start TEXT NOT NULL, window_end TEXT, values_json TEXT NOT NULL, received_at TEXT,
    PRIMARY KEY (user_id, window_start));
CREATE TABLE sessions (session_id INTEGER PRIMARY KEY, user_id TEXT NOT NULL, task_type TEXT, started_at_ms INTEGER, ended_at_ms INTEGER,
    status TEXT, end_reason TEXT, updated_at TEXT);
CREATE TABLE answers (session_id INTEGER NOT NULL, phase TEXT NOT NULL, answered_at_ms INTEGER NOT NULL, fatigue INTEGER, stress INTEGER,
    extras_json TEXT, PRIMARY KEY (session_id, phase, answered_at_ms));
"""


def _ms(text: str) -> int:
    return int(datetime.fromisoformat(text).timestamp() * 1000)


def build_db(dataset_dir, out_path) -> dict:
    """normal/ と abnormal/ の records.csv と windows.csv から、.db を作る(作り直す)。件数を返す"""
    dataset_dir, out_path = Path(dataset_dir), Path(out_path)
    if out_path.exists():
        out_path.unlink()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(out_path)
    connection.executescript(SCHEMA)
    count = {"normal": 0, "abnormal": 0, "no_window": 0}
    now = datetime.now().isoformat(timespec="seconds")
    for label in ("normal", "abnormal"):
        listing = dataset_dir / label / "records.csv"
        if not listing.exists():
            continue
        windows = {}
        for path in sorted((dataset_dir / label).glob("*/*/windows.csv")):
            with open(path, encoding="utf-8", newline="") as file:
                for row in csv.DictReader(file):
                    old = windows.get(row["window_start"])
                    if old is None or float(row.get("n_events") or 0) > float(old.get("n_events") or 0):
                        windows[row["window_start"]] = row
        with open(listing, encoding="utf-8", newline="") as file:
            for record in csv.DictReader(file):
                window = windows.get(record["window_start"])
                if window is None:
                    count["no_window"] += 1
                    continue
                session_id, user = int(record["session_id"]), record["user"]
                start_ms, end_ms = _ms(window["window_start"]), _ms(window["window_end"])
                connection.execute("INSERT OR REPLACE INTO windows VALUES (?,?,?,?,?)", (user, window["window_start"], window["window_end"], json.dumps(window, ensure_ascii=False), now))
                connection.execute("INSERT OR REPLACE INTO sessions VALUES (?,?,?,?,?,?,?,?)", (session_id, user, "sushida", start_ms, end_ms, "ended", "end", now))
                connection.execute("INSERT OR REPLACE INTO answers VALUES (?,?,?,?,?,?)", (session_id, "start", start_ms, 1, 1, "{}"))
                connection.execute("INSERT OR REPLACE INTO answers VALUES (?,?,?,?,?,?)", (session_id, "end", end_ms, int(record["fatigue"]), int(record["stress"]), "{}"))
                count[label] += 1
    connection.commit()
    connection.close()
    return count

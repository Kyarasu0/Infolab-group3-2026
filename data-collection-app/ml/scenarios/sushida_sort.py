"""寿司打の記録を、疲労・ストレスの点数で「通常」と「異常」に仕分けて、フォルダに分ける

  通常: 疲労もストレスも、normal_max 以下(関数の既定: 1)
  異常: abnormal_min を指定しないときは、どちらかが normal_max より大きい。指定したときは、どちらかが abnormal_min 以上
  除外: abnormal_min を指定したとき、通常でも異常でもない記録(例: normal_max=2・abnormal_min=4 なら、最大が3の記録)は、コピーしない(中間の点数は使わない)
  <データのフォルダ>/normal/ と /abnormal/ に、元と同じ形(<利用者>/<日付>/windows.csv・events.csv・raw/)で、その記録の分だけをコピーする
  (元のファイルは、移動も変更もしない。計測は、元の場所に書き続けるため)。各フォルダの records.csv に、記録の一覧(点数・メモ・窓)を書く。
  何度実行してもよい(normal/ と abnormal/ は、そのたびに作り直す)。
"""
import csv
import json
import shutil
import sqlite3
from datetime import timedelta
from pathlib import Path

from scenarios.sushida_samples import FATIGUE_NAME, STRESS_NAME, _time, match_records

LABELS = ("normal", "abnormal")
END_MARGIN = timedelta(seconds=5)        # 記録の終了から、これだけ後の打鍵まで、その記録のものとして数える


def _memos(hub_db: Path) -> dict:
    """記録ごとの、疲労・ストレスのメモ(自由記述)"""
    connection = sqlite3.connect(f"file:{hub_db}?mode=ro", uri=True)
    try:
        rows = connection.execute("SELECT id, values_json FROM sessions WHERE status='done'").fetchall()
    finally:
        connection.close()
    memos = {}
    for session_id, values_json in rows:
        values = {entry["base_name"]: entry["value"] for entry in json.loads(values_json or "[]")}
        memos[session_id] = (values.get("状況(疲労)") or "", values.get("状況(ストレス)") or "")
    return memos


def _read_events(folder: Path) -> tuple:
    path = folder / "events.csv"
    if not path.exists():
        return [], []
    with open(path, encoding="utf-8", newline="") as file:
        reader = csv.DictReader(file)
        return list(reader), list(reader.fieldnames or [])


def sort_records(hub_db, dataset_dir, normal_max: int = 1, min_events: int = 10, abnormal_min: int = None) -> dict:
    """仕分けて、コピーする。戻り値: 件数などの報告"""
    hub_db, dataset_dir = Path(hub_db), Path(dataset_dir)
    report = {}
    matched = match_records(hub_db, dataset_dir, min_events, report)
    memos = _memos(hub_db)
    for label in LABELS:                                              # 作り直す(元の利用者のフォルダには、触れない)
        shutil.rmtree(dataset_dir / label, ignore_errors=True)

    events_of, outputs, listing, excluded = {}, {}, {label: [] for label in LABELS}, []
    for session, window in sorted(matched, key=lambda pair: pair[0]["started"]):
        worst = max(session["fatigue"], session["stress"])
        if abnormal_min is not None and normal_max < worst < abnormal_min:           # 中間の点数は、使わない
            excluded.append(session["id"])
            continue
        label = "normal" if worst <= normal_max else "abnormal"
        source = window["_folder"]
        destination = dataset_dir / label / session["user"] / source.name
        destination.mkdir(parents=True, exist_ok=True)
        # 1. 窓の1行
        entry = outputs.setdefault(destination, {"windows": [], "events": [], "window_fields": None, "event_fields": []})
        entry["windows"].append({key: value for key, value in window.items() if not key.startswith("_")})
        entry["window_fields"] = [key for key in window if not key.startswith("_")]
        # 2. 打鍵: その窓のもので、この記録の間(終了の少し後まで)の打鍵だけ
        if source not in events_of:
            events_of[source] = _read_events(source)
        rows, fields = events_of[source]
        entry["event_fields"] = fields
        mine = [row for row in rows if row["window_start"] == window["window_start"]
                and session["started"] <= _time(row["time"]) <= session["ended"] + END_MARGIN]
        entry["events"] += mine
        # 3. 生データ(窓の開始時刻の名前のファイル)
        raw = source / "raw" / (window["_start"].strftime("%H%M%S") + ".npz")
        if raw.exists():
            (destination / "raw").mkdir(exist_ok=True)
            shutil.copy2(raw, destination / "raw" / raw.name)
        listing[label].append({
            "session_id": session["id"], "user": session["user"], "started_at": session["started"].isoformat(),
            "ended_at": session["ended"].isoformat(), "fatigue": session["fatigue"], "stress": session["stress"],
            "window_start": window["window_start"], "n_events": window.get("n_events"), "events_copied": len(mine), "events_kept": sum(row.get("kept") == "1" for row in mine),
            "fatigue_memo": memos.get(session["id"], ("", ""))[0], "stress_memo": memos.get(session["id"], ("", ""))[1]})

    # 4. 書き出す
    for destination, entry in outputs.items():
        for name, fields, rows in (("windows.csv", entry["window_fields"], entry["windows"]), ("events.csv", entry["event_fields"], entry["events"])):
            if fields:
                with open(destination / name, "w", encoding="utf-8", newline="") as file:
                    writer = csv.DictWriter(file, fieldnames=fields)
                    writer.writeheader()
                    writer.writerows(rows)
    for label, rows in listing.items():
        if rows:
            with open(dataset_dir / label / "records.csv", "w", encoding="utf-8", newline="") as file:
                writer = csv.DictWriter(file, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)
    report.update({"normal": len(listing["normal"]), "abnormal": len(listing["abnormal"]), "normal_max": normal_max, "abnormal_min": abnormal_min, "excluded_ids": excluded,
                   "normal_ids": [r["session_id"] for r in listing["normal"]], "abnormal_ids": [r["session_id"] for r in listing["abnormal"]]})
    return report

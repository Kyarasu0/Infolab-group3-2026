"""作業の記録を、ml/data/<フォームの保存先>/sessions.json に書き出す(計測のデータと同じフォルダに、答えを置くため)

データベースが正で、この JSON は、その写し(記録のたびに、そのフォームの分を、全部書き直す)。
"""
import json
import os
import sqlite3
from datetime import datetime

from functions import backend_settings


def sessions_file(data_folder: str):
    return backend_settings.ML_DATA_DIR / data_folder / "sessions.json"


def write_sessions(conn: sqlite3.Connection, form_id: int) -> None:
    """そのフォームの、記録済みの作業を、全部書き出す。書き出せなくても、記録そのものは、止めない"""
    form = conn.execute("SELECT * FROM forms WHERE id = ?", (form_id,)).fetchone()
    rows = conn.execute("SELECT * FROM sessions WHERE form_id = ? AND status = 'done' ORDER BY id", (form_id,)).fetchall()
    sessions = []
    for row in rows:
        values = json.loads(row["values_json"])
        sessions.append({
            "id": row["id"], "user_id": row["collect_name"], "started_at": row["started_at"], "ended_at": row["ended_at"],
            "duration_sec": round((datetime.fromisoformat(row["ended_at"]) - datetime.fromisoformat(row["started_at"])).total_seconds()),
            "answered_at": row["answered_at"],
            "answers": {value["name"]: value["value"] for value in values},            # 例: {"疲労(開始前)": 2, "疲労(終了後)": 4}
            "details": values,
        })
    path = sessions_file(form["data_folder"])
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps({"form": form["name"], "data_folder": form["data_folder"], "sessions": sessions},
                                        ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporary, path)
    except OSError as error:
        print(f"[export] {path} に書き出せませんでした: {error}", flush=True)

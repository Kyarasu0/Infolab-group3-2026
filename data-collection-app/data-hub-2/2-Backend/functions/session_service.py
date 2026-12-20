"""作業(session)1回分の流れ: 開始前アンケート → スタート → 計測中 → 作業終わり → 終了後アンケート → 記録

  measuring(計測中) → answering(作業終わり。終了後アンケートの入力待ち) → done(記録した)
  終了後アンケートが無いフォームは、作業終わりで、answering を通らずに done になる。どの途中でも、中止できる(cancelled)。
  作業は、同時に1つだけ(センサは、同時に1つのプログラムしか読めない)。
スタートしたときの、フォームの特徴量は、作業に写して持つ(あとで特徴量を編集しても、この作業の項目は変わらない)。
計測のデータ(collect-2)と、記録(sessions.json)は、フォームごとの ml/data/<フォルダ>/ に置く。
"""
import json
import sqlite3
from datetime import datetime
from typing import Optional

from functions import backend_settings, calibration_status, collector, environment_service, export_service, form_service, sync_service, user_service
from functions.answer_validation import validate_answers
from functions.database import now_text
from functions.errors import Conflict, Invalid, NotFound

ACTIVE_STATUSES = ("measuring", "answering")


def _row_to_session(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    features = json.loads(row["features_json"])
    folder = conn.execute("SELECT data_folder FROM forms WHERE id = ?", (row["form_id"],)).fetchone()
    return {
        "id": row["id"], "form_id": row["form_id"], "form_name": row["form_name"], "data_folder": folder["data_folder"] if folder else None,
        "user_id": row["collect_name"], "user_display_name": _display_name(conn, row["collect_name"]), "status": row["status"], "started_at": row["started_at"], "ended_at": row["ended_at"],
        "collect_enabled": bool(row["collect_enabled"]), "before_features": features["before"], "after_features": features["after"],
        "sensor": backend_settings.collect_sensor() if row["collect_enabled"] else None,      # 今の設定(記録のセンサは、計測データの meta.json に残る)
        "before_values": json.loads(row["before_values_json"]),
        "environment_id": row["environment_id"], "environment_name": _environment_name(conn, row["environment_id"]),
        "tuning": bool(folder and folder["data_folder"] == form_service.TUNING_FOLDER),       # 閾値決めの寿司打か
    }


def _environment_name(conn: sqlite3.Connection, environment_id: Optional[int]) -> Optional[str]:
    row = None if environment_id is None else conn.execute("SELECT name FROM environments WHERE id = ?", (environment_id,)).fetchone()
    return row["name"] if row else None


def _display_name(conn: sqlite3.Connection, user_id: str) -> str:
    row = conn.execute("SELECT display_name FROM users WHERE user_id = ?", (user_id,)).fetchone()
    return row["display_name"] if row else ""


def get_session(conn: sqlite3.Connection, session_id: int) -> dict:
    row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
    if row is None:
        raise NotFound(f"作業が見つかりません: {session_id}")
    return _row_to_session(conn, row)


def active_session(conn: sqlite3.Connection) -> Optional[dict]:
    """計測中・入力待ちの作業(なければ None)"""
    row = conn.execute(
        f"SELECT * FROM sessions WHERE status IN ({','.join('?' * len(ACTIVE_STATUSES))}) ORDER BY id DESC LIMIT 1",
        ACTIVE_STATUSES).fetchone()
    return None if row is None else _row_to_session(conn, row)


def check_can_start(conn: sqlite3.Connection, environment_id: Optional[int]) -> None:
    """作業を始められるか(選んだ環境が使えて、ほかの作業・data-hub の計測が動いていない)。始められなければ例外"""
    # 1. 選んだ環境(登録済みで、使っていて、センサがこのラズパイのセンサと同じ)
    if environment_id is not None:
        environment = environment_service.get_environment(conn, environment_id)
        if not environment["active"]:
            raise Invalid(f"この環境は、使っていない設定です: {environment['name']}(登録モードで、使っているに戻せます)")
        if collector.enabled() and environment["sensor"] != backend_settings.collect_sensor():
            raise Conflict(f"この環境のセンサは {environment['sensor'].upper()} ですが、この計測は {backend_settings.collect_sensor().upper()} で動いています")

    # 2. 作業は、同時に1つだけ。data-hub の collect が動いていたら、始めない(センサの取り合いになる)
    if active_session(conn) is not None:
        raise Conflict("作業中のものがあります。先に、作業終わり(または中止)にしてください")
    if collector.collect1_running():
        raise Conflict("data-hub の計測(collect)が動いています。先に、そちらを止めてください(センサは、同時に1つのプログラムしか読めません)")


def start_session(conn: sqlite3.Connection, form_id: int, user_id: str, before_values: dict, environment_id: Optional[int] = None) -> dict:
    # 1. 登録済みで、参加中の利用者(利用者IDが、計測データのフォルダ名 = collect.py の --name になる)
    user = user_service.require_active_user(conn, user_id)

    # 2. 環境・ほかの作業の確認
    check_can_start(conn, environment_id)

    # 3. 開始前アンケートの答えを検査する(アンケートが無いフォームでは、答えは要らない)
    form = form_service.get_form(conn, form_id)
    before = validate_answers(form["before_features"], before_values, "before")

    # 4. 作業を記録して、計測を始める(計測を動かしていない PC では、記録だけ)
    session_id = conn.execute(
        "INSERT INTO sessions (form_id, form_name, collect_name, environment_id, status, collect_enabled, features_json, before_values_json, started_at)"
        " VALUES (?, ?, ?, ?, 'measuring', ?, ?, ?, ?)",
        (form_id, form["name"], user["user_id"], environment_id, int(collector.enabled()),
         json.dumps({"before": form["before_features"], "after": form["after_features"]}, ensure_ascii=False),
         json.dumps(before, ensure_ascii=False), now_text())).lastrowid
    collector.start(session_id, user["user_id"], backend_settings.ML_DATA_DIR / form["data_folder"], environment_id)
    return get_session(conn, session_id)


def _require_status(session: dict, *allowed: str, doing: str) -> None:
    if session["status"] not in allowed:
        names = {"measuring": "計測中", "answering": "入力待ち", "done": "記録済み", "cancelled": "中止済み"}
        raise Conflict(f"{names[session['status']]}の作業では、{doing}できません")


def _finish(conn: sqlite3.Connection, session_id: int, form_id: int, values: list) -> None:
    """答えをそろえて記録し、ml/data/<フォルダ>/sessions.json に書き出す"""
    conn.execute("UPDATE sessions SET status = 'done', answered_at = ?, values_json = ? WHERE id = ?",
                 (now_text(), json.dumps(values, ensure_ascii=False), session_id))
    calibration_status.forget(session_id)
    export_service.write_sessions(conn, form_id)
    folder = conn.execute("SELECT data_folder FROM forms WHERE id = ?", (form_id,)).fetchone()
    sync_service.request(folder["data_folder"] if folder else None)          # 全体用ML(Jetson)へ送る(送り先があるときだけ。裏で)


def end_session(conn: sqlite3.Connection, session_id: int) -> dict:
    """「作業終わり」: 計測を止める。終了後アンケートがあれば入力待ち、なければ、記録して終わる"""
    session = get_session(conn, session_id)
    _require_status(session, "measuring", doing="作業終わりに")
    collector.stop(session_id, session["user_id"])
    conn.execute("UPDATE sessions SET ended_at = ?, status = ? WHERE id = ?",
                 (now_text(), "answering" if session["after_features"] else "done", session_id))
    if not session["after_features"]:
        _finish(conn, session_id, session["form_id"], session["before_values"])
    return get_session(conn, session_id)


def cancel_session(conn: sqlite3.Connection, session_id: int) -> dict:
    """作業を中止する(計測を止めて、記録しない)"""
    session = get_session(conn, session_id)
    _require_status(session, "measuring", "answering", doing="中止")
    if session["status"] == "measuring":
        collector.stop(session_id, session["user_id"])
    conn.execute("UPDATE sessions SET status = 'cancelled', ended_at = COALESCE(ended_at, ?) WHERE id = ?", (now_text(), session_id))
    calibration_status.forget(session_id)
    return get_session(conn, session_id)


def calibration(conn: sqlite3.Connection, session_id: int) -> dict:
    """計測の準備の段階(計測を動かしていない作業は、phase = none)"""
    session = get_session(conn, session_id)
    return calibration_status.status(session_id, enabled=session["collect_enabled"])


def recalibrate(conn: sqlite3.Connection, session_id: int) -> dict:
    """計測の準備をやり直す(計測を止めて、始め直す。環境の基準は使わず、静止5秒+タイピング30秒を、もう一度)"""
    session = get_session(conn, session_id)
    _require_status(session, "measuring", doing="準備をやり直し")
    if not session["collect_enabled"]:
        raise Conflict("この PC では計測を動かしていません(試し用)")
    data_dir = backend_settings.ML_DATA_DIR / session["data_folder"]
    collector.stop(session_id, session["user_id"])
    collector.start(session_id, session["user_id"], data_dir, session["environment_id"], use_reference=False,
                    tuning=session["data_folder"] == form_service.TUNING_FOLDER)          # 止まるのを待ってから始める(collector の中で待つ)
    return calibration_status.status(session_id)


def record_answer(conn: sqlite3.Connection, session_id: int, values: dict) -> dict:
    """作業終わりのあと、終了後アンケートの答えを記録する(開始前アンケートの答えと合わせて、1つの記録になる)"""
    session = get_session(conn, session_id)
    _require_status(session, "answering", doing="答えを記録")
    after = validate_answers(session["after_features"], values, "after")
    _finish(conn, session_id, session["form_id"], session["before_values"] + after)
    return _row_to_record(conn, conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone())


def _row_to_record(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    started, ended = datetime.fromisoformat(row["started_at"]), datetime.fromisoformat(row["ended_at"])
    folder = conn.execute("SELECT data_folder FROM forms WHERE id = ?", (row["form_id"],)).fetchone()
    return {
        "id": row["id"], "form_id": row["form_id"], "form_name": row["form_name"], "data_folder": folder["data_folder"] if folder else None,
        "user_id": row["collect_name"], "user_display_name": _display_name(conn, row["collect_name"]),
        "started_at": row["started_at"], "ended_at": row["ended_at"], "duration_sec": round((ended - started).total_seconds()), "answered_at": row["answered_at"], "values": json.loads(row["values_json"]),
    }


def get_record(conn: sqlite3.Connection, session_id: int) -> dict:
    """記録(答えまで終えた作業)1件。まだ答え終えていない・無い作業は NotFound"""
    row = conn.execute("SELECT * FROM sessions WHERE id = ? AND status = 'done'", (session_id,)).fetchone()
    if row is None:
        raise NotFound(f"記録が見つかりません: {session_id}")
    return _row_to_record(conn, row)


def list_records(conn: sqlite3.Connection, form_id: int, limit: int) -> list:
    """フォームの記録(答えまで終えた作業)を、新しい順に返す"""
    form_service.get_form(conn, form_id)                           # 無ければ NotFound
    limit = max(1, min(limit, 10000))
    rows = conn.execute("SELECT * FROM sessions WHERE form_id = ? AND status = 'done' ORDER BY id DESC LIMIT ?", (form_id, limit))
    return [_row_to_record(conn, row) for row in rows]

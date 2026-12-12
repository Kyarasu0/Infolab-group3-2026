"""利用者の登録・一覧・直し(data-hub の利用者の登録と同じ考え方)

user_id は、計測データのフォルダ名(collect-2 の --name)になる。登録のときに、小文字にそろえる。
削除はしない(記録が残るため)。参加を終えた人は、active を false にする(スタートで選べなくなる)。
"""
import re
import sqlite3

from functions.database import now_text
from functions.errors import Conflict, Invalid, NotFound

USER_ID = re.compile(r"^[a-z0-9_-]{1,32}$")
DISPLAY_NAME_MAX, NOTE_MAX = 64, 1000


def _row_to_user(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    records = conn.execute("SELECT COUNT(*) FROM sessions WHERE collect_name = ? AND status = 'done'", (row["user_id"],)).fetchone()[0]
    return {"user_id": row["user_id"], "display_name": row["display_name"], "active": bool(row["active"]), "note": row["note"],
            "record_count": records, "created_at": row["created_at"], "updated_at": row["updated_at"]}


def list_users(conn: sqlite3.Connection) -> list:
    return [_row_to_user(conn, row) for row in conn.execute("SELECT * FROM users ORDER BY user_id")]


def get_user(conn: sqlite3.Connection, user_id: str) -> dict:
    row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id.strip().lower(),)).fetchone()
    if row is None:
        raise NotFound(f"利用者が登録されていません: {user_id}")
    return _row_to_user(conn, row)


def _clean_text(value: str, label: str, limit: int) -> str:
    value = value.strip()
    if len(value) > limit:
        raise Invalid(f"{label}は、{limit}文字までにしてください")
    return value


def create_user(conn: sqlite3.Connection, user_id: str, display_name: str, note: str, active: bool) -> dict:
    # 1. 利用者ID(英小文字・数字・- _。大文字は、小文字にそろえる)
    user_id = user_id.strip().lower()
    if not USER_ID.match(user_id):
        raise Invalid("利用者IDは、英数字と - _ で、32文字までにしてください(例: hayashi)")
    if conn.execute("SELECT 1 FROM users WHERE user_id = ?", (user_id,)).fetchone():
        raise Conflict(f"その利用者IDは、すでに登録されています: {user_id}")

    # 2. 登録する
    now = now_text()
    conn.execute("INSERT INTO users (user_id, display_name, active, note, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                 (user_id, _clean_text(display_name, "表示名", DISPLAY_NAME_MAX), int(active), _clean_text(note, "メモ", NOTE_MAX), now, now))
    return get_user(conn, user_id)


def update_user(conn: sqlite3.Connection, user_id: str, display_name, note, active) -> dict:
    """送った項目(None でないもの)だけ、書き換える"""
    current = get_user(conn, user_id)                                   # 無ければ NotFound
    conn.execute("UPDATE users SET display_name = ?, note = ?, active = ?, updated_at = ? WHERE user_id = ?", (
        current["display_name"] if display_name is None else _clean_text(display_name, "表示名", DISPLAY_NAME_MAX),
        current["note"] if note is None else _clean_text(note, "メモ", NOTE_MAX),
        int(current["active"] if active is None else active), now_text(), current["user_id"]))
    return get_user(conn, user_id)


def require_active_user(conn: sqlite3.Connection, user_id: str) -> dict:
    """スタートできる利用者か(登録済みで、参加中)"""
    user = get_user(conn, user_id)
    if not user["active"]:
        raise Invalid(f"この利用者は、参加を終えています: {user['user_id']}(利用者の画面で、参加中に戻せます)")
    return user

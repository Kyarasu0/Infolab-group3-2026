"""計測の環境の登録・一覧・直し

環境は、センサの貼り方・机・PC などのまとまり。同じ環境なら、計測の準備(静止・タイピングの基準)を使い回せるようにするための土台。
名前は重ならない。削除はしない(使っていない環境は、active を false にする)。
"""
import sqlite3

from functions import backend_settings
from functions.database import now_text
from functions.errors import Conflict, Invalid, NotFound

NAME_MAX, NOTE_MAX = 40, 1000


def _row_to_environment(row: sqlite3.Row) -> dict:
    return {"id": row["id"], "name": row["name"], "sensor": row["sensor"], "note": row["note"], "active": bool(row["active"]),
            "created_at": row["created_at"], "updated_at": row["updated_at"]}


def list_environments(conn: sqlite3.Connection) -> list:
    return [_row_to_environment(row) for row in conn.execute("SELECT * FROM environments ORDER BY id")]


def get_environment(conn: sqlite3.Connection, environment_id: int) -> dict:
    row = conn.execute("SELECT * FROM environments WHERE id = ?", (environment_id,)).fetchone()
    if row is None:
        raise NotFound(f"環境が登録されていません: {environment_id}")
    return _row_to_environment(row)


def _clean_name(conn: sqlite3.Connection, name: str, own_id=None) -> str:
    name = name.strip()
    if not name:
        raise Invalid("環境の名前を入力してください")
    if len(name) > NAME_MAX:
        raise Invalid(f"環境の名前は、{NAME_MAX}文字までにしてください")
    other = conn.execute("SELECT id FROM environments WHERE name = ?", (name,)).fetchone()
    if other is not None and other["id"] != own_id:
        raise Conflict(f"その名前の環境は、すでに登録されています: {name}")
    return name


def _clean_sensor(sensor: str) -> str:
    sensor = sensor.strip().lower()
    if sensor not in backend_settings.SENSORS:
        raise Invalid(f"センサは、{' か '.join(backend_settings.SENSORS)} にしてください")
    return sensor


def _clean_note(note: str) -> str:
    note = note.strip()
    if len(note) > NOTE_MAX:
        raise Invalid(f"メモは、{NOTE_MAX}文字までにしてください")
    return note


def create_environment(conn: sqlite3.Connection, name: str, sensor: str, note: str, active: bool) -> dict:
    now = now_text()
    cursor = conn.execute("INSERT INTO environments (name, sensor, note, active, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                          (_clean_name(conn, name), _clean_sensor(sensor), _clean_note(note), int(active), now, now))
    return get_environment(conn, cursor.lastrowid)


def update_environment(conn: sqlite3.Connection, environment_id: int, name, sensor, note, active) -> dict:
    """送った項目(None でないもの)だけ、書き換える"""
    current = get_environment(conn, environment_id)                     # 無ければ NotFound
    conn.execute("UPDATE environments SET name = ?, sensor = ?, note = ?, active = ?, updated_at = ? WHERE id = ?", (
        current["name"] if name is None else _clean_name(conn, name, environment_id),
        current["sensor"] if sensor is None else _clean_sensor(sensor),
        current["note"] if note is None else _clean_note(note),
        int(current["active"] if active is None else active), now_text(), environment_id))
    return get_environment(conn, environment_id)

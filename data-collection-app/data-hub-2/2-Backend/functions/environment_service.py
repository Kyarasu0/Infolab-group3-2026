"""計測の環境の登録・一覧・直し

環境は、センサの貼り方・机・PC などのまとまり。同じ環境なら、計測の準備(静止・タイピングの基準)を使い回せるようにするための土台。
名前は重ならない。削除はしない(使っていない環境は、active を false にする)。
"""
import json
import math
import sqlite3
import statistics
from typing import Optional

from functions import backend_settings
from functions.database import now_text
from functions.errors import Conflict, Invalid, NotFound

NAME_MAX, NOTE_MAX = 40, 1000
REQUIRED = 5                                       # 基準に使う、準備の回数(使えるものの直近)
NOISE_LIMIT_MG = {"adxl345": 45, "adxl355": 8}     # 静止時ノイズが、これより大きい準備は、基準に使わない(collect.py の警告と同じ)
DETECT_VERSION = "0.4"                             # collect-2 の打鍵の数え方の版(collect.py の DETECT_VERSION と同じ)。この版の準備だけを基準に使う
REFERENCE_FIELDS = ("threshold_g", "noise_threshold_g", "noise_mg", "floor_ref_g", "effective_rate_hz", "amp_max_g", "centroid_lo_hz", "centroid_hi_hz", "peak_median_g")


def _row_to_environment(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    usable = conn.execute("SELECT COUNT(*) FROM environment_calibrations WHERE environment_id = ? AND usable = 1", (row["id"],)).fetchone()[0]
    reference = _reference(conn, row["id"])
    return {"id": row["id"], "name": row["name"], "sensor": row["sensor"], "note": row["note"], "active": bool(row["active"]),
            "calibration": {"usable_count": usable, "required": REQUIRED, "ready": reference is not None, "reference": reference},
            "threshold": threshold_summary(applied_threshold(conn, row["id"])),
            "tuning_games": conn.execute("SELECT COUNT(*) FROM sessions s JOIN forms f ON f.id = s.form_id"
                                         " WHERE f.data_folder = '_tuning' AND s.environment_id = ? AND s.status = 'done'", (row["id"],)).fetchone()[0],
            "created_at": row["created_at"], "updated_at": row["updated_at"]}


def list_environments(conn: sqlite3.Connection) -> list:
    return [_row_to_environment(conn, row) for row in conn.execute("SELECT * FROM environments ORDER BY id")]


def get_environment(conn: sqlite3.Connection, environment_id: int) -> dict:
    row = conn.execute("SELECT * FROM environments WHERE id = ?", (environment_id,)).fetchone()
    if row is None:
        raise NotFound(f"環境が登録されていません: {environment_id}")
    return _row_to_environment(conn, row)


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


# ---------------------------------------------------------------------------
# 計測の準備(静止+タイピング)の結果と、基準
# ---------------------------------------------------------------------------
def _is_usable(calibration: dict, sensor: str) -> bool:
    """基準に使える準備か: 今の版の数え方で準備していて、タイピングの基準が取れていて(打鍵が足りている)、静止時ノイズが大きすぎず、FIFO の溢れが無い
    (前の版 0.3 の準備は、閾値が静止時のノイズだけで決まっていて、ADXL355 では低すぎるため、基準に使わない。記録には残る)"""
    return (str(calibration.get("detect_version", "")) == DETECT_VERSION
            and calibration.get("amp_max_g") is not None and calibration.get("centroid_lo_hz") is not None
            and calibration.get("noise_mg", math.inf) <= NOISE_LIMIT_MG.get(sensor, 45) and not calibration.get("fifo_overflow"))


def add_calibration(conn: sqlite3.Connection, environment_id: int, session_id: Optional[int], calibration: dict) -> Optional[dict]:
    """準備の結果を、環境に残す(基準を使った計測は、準備の結果ではないので、残さない)"""
    if calibration.get("from_reference"):
        return None
    environment = get_environment(conn, environment_id)
    cursor = conn.execute("INSERT INTO environment_calibrations (environment_id, session_id, measured_at, usable, values_json) VALUES (?, ?, ?, ?, ?)",
                          (environment_id, session_id, now_text(), int(_is_usable(calibration, environment["sensor"])), json.dumps(calibration, ensure_ascii=False)))
    return _calibration_row(conn.execute("SELECT * FROM environment_calibrations WHERE id = ?", (cursor.lastrowid,)).fetchone())


def _calibration_row(row: sqlite3.Row) -> dict:
    values = json.loads(row["values_json"])
    return {"id": row["id"], "environment_id": row["environment_id"], "session_id": row["session_id"], "measured_at": row["measured_at"], "usable": bool(row["usable"]),
            "threshold_mg": round(values["threshold_g"] * 1000, 1), "noise_mg": round(values["noise_mg"], 1), "ref_events": values.get("ref_events"),
            "amp_max_g": values.get("amp_max_g"), "centroid_lo_hz": values.get("centroid_lo_hz"), "centroid_hi_hz": values.get("centroid_hi_hz"),
            "detect_version": values.get("detect_version") or "0.3"}


def list_calibrations(conn: sqlite3.Connection, environment_id: int, limit: int = 20) -> list:
    """準備の記録を、新しい順に返す"""
    get_environment(conn, environment_id)                               # 無ければ NotFound
    rows = conn.execute("SELECT * FROM environment_calibrations WHERE environment_id = ? ORDER BY id DESC LIMIT ?", (environment_id, max(1, min(limit, 200))))
    return [_calibration_row(row) for row in rows]


def _reference(conn: sqlite3.Connection, environment_id: int) -> Optional[dict]:
    """基準: 使える準備の直近 REQUIRED 回の、項目ごとの中央値(REQUIRED 回に満たなければ None)"""
    rows = conn.execute("SELECT values_json FROM environment_calibrations WHERE environment_id = ? AND usable = 1 ORDER BY id DESC LIMIT ?",
                        (environment_id, REQUIRED)).fetchall()
    if len(rows) < REQUIRED:
        return None
    values = [json.loads(row["values_json"]) for row in rows]
    reference = {field: statistics.median(value[field] for value in values) for field in REFERENCE_FIELDS}
    gravity = [statistics.median(value["gravity"][axis] for value in values) for axis in range(3)]
    reference.update(gravity=gravity, gravity_g=math.sqrt(sum(component ** 2 for component in gravity)), based_on=len(values), detect_version=DETECT_VERSION)
    return reference


def get_reference(conn: sqlite3.Connection, environment_id: int) -> Optional[dict]:
    """計測に渡す基準。閾値を決めた環境なら、その閾値(tuned)を優先する。なければ、準備の直近の中央値(なければ None)"""
    get_environment(conn, environment_id)
    tuned = applied_threshold(conn, environment_id)
    return tuned["result"]["reference"] if tuned else _reference(conn, environment_id)


# ---------------------------------------------------------------------------
# 環境の閾値(閾値決めの寿司打から探したもの)
# ---------------------------------------------------------------------------
def _threshold_row(row: Optional[sqlite3.Row]) -> Optional[dict]:
    if row is None:
        return None
    return {"id": row["id"], "environment_id": row["environment_id"], "created_at": row["created_at"], "applied": bool(row["applied"]),
            "result": json.loads(row["result_json"])}


def applied_threshold(conn: sqlite3.Connection, environment_id: int) -> Optional[dict]:
    """使うと決めた閾値(なければ None)"""
    return _threshold_row(conn.execute("SELECT * FROM environment_thresholds WHERE environment_id = ? AND applied = 1 ORDER BY id DESC LIMIT 1",
                                       (environment_id,)).fetchone())


def latest_threshold(conn: sqlite3.Connection, environment_id: int) -> Optional[dict]:
    """直近に探した閾値(使うと決めたかに関係なく)"""
    return _threshold_row(conn.execute("SELECT * FROM environment_thresholds WHERE environment_id = ? ORDER BY id DESC LIMIT 1",
                                       (environment_id,)).fetchone())


def threshold_summary(threshold: Optional[dict]) -> Optional[dict]:
    """画面に出す、閾値の要点(閾値・各回の比・全部が ±10% に入ったか)"""
    if threshold is None:
        return None
    result = threshold["result"]
    return {"id": threshold["id"], "created_at": threshold["created_at"], "applied": threshold["applied"],
            "threshold_mg": result["threshold_mg"], "within": result["within"], "tolerance": result["tolerance"],
            "games": result["games"], "based_on": result["reference"]["based_on"]}


def save_threshold(conn: sqlite3.Connection, environment_id: int, result: dict) -> dict:
    cursor = conn.execute("INSERT INTO environment_thresholds (environment_id, created_at, applied, result_json) VALUES (?, ?, 0, ?)",
                          (environment_id, now_text(), json.dumps(result, ensure_ascii=False)))
    return _threshold_row(conn.execute("SELECT * FROM environment_thresholds WHERE id = ?", (cursor.lastrowid,)).fetchone())


def apply_threshold(conn: sqlite3.Connection, environment_id: int, threshold_id: int) -> dict:
    """探した閾値を、この環境で使うと決める(前に使っていた閾値は、使わなくなる)"""
    row = conn.execute("SELECT * FROM environment_thresholds WHERE id = ? AND environment_id = ?", (threshold_id, environment_id)).fetchone()
    if row is None:
        raise NotFound(f"閾値の結果が見つかりません: {threshold_id}")
    conn.execute("UPDATE environment_thresholds SET applied = 0 WHERE environment_id = ?", (environment_id,))
    conn.execute("UPDATE environment_thresholds SET applied = 1 WHERE id = ?", (threshold_id,))
    return get_environment(conn, environment_id)

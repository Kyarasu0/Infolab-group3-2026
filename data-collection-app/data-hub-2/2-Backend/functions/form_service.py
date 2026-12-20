"""フォーム(開始前アンケートと終了後アンケートに、特徴量を、順に入れたもの)の作成・編集・削除・一覧

フォームを作るのは、名前を付けて、特徴量を入れていくだけ。アンケートは2つあり(開始前 = before、終了後 = after)、どちらかだけでもよい。
同じ特徴量を両方に入れると、答えは、「疲労(開始前)」「疲労(終了後)」のように、別々に記録される。
フォームごとに、ml/data/ の中の保存先のフォルダが違う(data_folder)。
"""
import re
import sqlite3
import uuid
from typing import Optional

from functions import feature_service
from functions.database import now_text
from functions.errors import Conflict, Invalid, NotFound

NAME_MAX = 40
DATA_FOLDER = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
ACTIVE_STATUSES = ("measuring", "answering")
PHASES = ("before", "after")


def _features_of(conn: sqlite3.Connection, form_id: int, phase: str) -> list:
    rows = conn.execute(
        "SELECT feature_id FROM form_features WHERE form_id = ? AND phase = ? ORDER BY position", (form_id, phase)).fetchall()
    return [feature_service.get_feature(conn, row["feature_id"]) for row in rows]


def _row_to_form(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    records = conn.execute(
        "SELECT COUNT(*) FROM sessions WHERE form_id = ? AND status = 'done'", (row["id"],)).fetchone()[0]
    return {"id": row["id"], "name": row["name"], "data_folder": row["data_folder"],
            "before_features": _features_of(conn, row["id"], "before"), "after_features": _features_of(conn, row["id"], "after"),
            "record_count": records, "created_at": row["created_at"], "updated_at": row["updated_at"]}


TUNING_FOLDER = "_tuning"            # 閾値決めの寿司打の、内部のフォーム(tuning_service が作る)。一覧には出さない


def list_forms(conn: sqlite3.Connection) -> list:
    return [_row_to_form(conn, row) for row in conn.execute("SELECT * FROM forms WHERE data_folder != ? ORDER BY id", (TUNING_FOLDER,))]


def get_form(conn: sqlite3.Connection, form_id: int) -> dict:
    row = conn.execute("SELECT * FROM forms WHERE id = ?", (form_id,)).fetchone()
    if row is None:
        raise NotFound(f"フォームが見つかりません: {form_id}")
    return _row_to_form(conn, row)


def _clean_name(conn: sqlite3.Connection, name: str, own_id: Optional[int]) -> str:
    name = name.strip()
    if not name or len(name) > NAME_MAX:
        raise Invalid(f"フォームの名前は、1〜{NAME_MAX}文字で入力してください")
    row = conn.execute("SELECT id FROM forms WHERE name = ?", (name,)).fetchone()
    if row is not None and row["id"] != own_id:
        raise Conflict(f"同じ名前のフォームが、すでにあります: {name}")
    return name


def _clean_folder(conn: sqlite3.Connection, folder: str, own_id: Optional[int]) -> str:
    folder = folder.strip()
    if folder == TUNING_FOLDER:
        raise Invalid(f"保存先のフォルダ名 {TUNING_FOLDER} は、閾値決めの計測が使うので、使えません")
    if not DATA_FOLDER.match(folder):
        raise Invalid("保存先のフォルダ名は、英数字と - _ で、40文字までにしてください")
    row = conn.execute("SELECT id, name FROM forms WHERE data_folder = ?", (folder,)).fetchone()
    if row is not None and row["id"] != own_id:
        raise Conflict(f"その保存先のフォルダは、フォーム「{row['name']}」が使っています: {folder}")
    return folder


def _clean_feature_ids(conn: sqlite3.Connection, before_ids: list, after_ids: list) -> None:
    # 1. 少なくとも、どちらかのアンケートに、特徴量が要る
    if not before_ids and not after_ids:
        raise Invalid("開始前アンケートか終了後アンケートに、特徴量を、1つ以上入れてください")
    # 2. 同じアンケートの中で、重ならない・全部ある(両方のアンケートに、同じ特徴量を入れるのは、よい)
    known = {row["id"] for row in conn.execute("SELECT id FROM features")}
    for title, ids in (("開始前アンケート", before_ids), ("終了後アンケート", after_ids)):
        if len(set(ids)) != len(ids):
            raise Invalid(f"{title}に、同じ特徴量が、2回入っています")
        missing = [feature_id for feature_id in ids if feature_id not in known]
        if missing:
            raise Invalid(f"特徴量が見つかりません: {', '.join(map(str, missing))}")


def _put_features(conn: sqlite3.Connection, form_id: int, before_ids: list, after_ids: list) -> None:
    conn.execute("DELETE FROM form_features WHERE form_id = ?", (form_id,))
    rows = [(form_id, feature_id, phase, position) for phase, ids in (("before", before_ids), ("after", after_ids))
            for position, feature_id in enumerate(ids)]
    conn.executemany("INSERT INTO form_features (form_id, feature_id, phase, position) VALUES (?, ?, ?, ?)", rows)


def _default_folder(conn: sqlite3.Connection, form_id: int) -> str:
    """保存先を決めなかったときの名前: form-<id>(すでに使われていれば、番号を足す)"""
    folder, number = f"form-{form_id}", 1
    while conn.execute("SELECT 1 FROM forms WHERE data_folder = ?", (folder,)).fetchone():
        number += 1
        folder = f"form-{form_id}-{number}"
    return folder


def create_form(conn: sqlite3.Connection, name: str, data_folder: Optional[str], before_ids: list, after_ids: list) -> dict:
    name = _clean_name(conn, name, None)
    _clean_feature_ids(conn, before_ids, after_ids)
    folder = _clean_folder(conn, data_folder, None) if data_folder and data_folder.strip() else f"tmp-{uuid.uuid4().hex[:12]}"
    now = now_text()
    form_id = conn.execute("INSERT INTO forms (name, data_folder, created_at, updated_at) VALUES (?, ?, ?, ?)", (name, folder, now, now)).lastrowid
    if folder.startswith("tmp-") and not (data_folder and data_folder.strip()):
        conn.execute("UPDATE forms SET data_folder = ? WHERE id = ?", (_default_folder(conn, form_id), form_id))
    _put_features(conn, form_id, before_ids, after_ids)
    return get_form(conn, form_id)


def update_form(conn: sqlite3.Connection, form_id: int, name: str, data_folder: Optional[str], before_ids: list, after_ids: list) -> dict:
    current = get_form(conn, form_id)                       # 無ければ NotFound
    name = _clean_name(conn, name, form_id)
    _clean_feature_ids(conn, before_ids, after_ids)

    # 保存先は、省略すれば、今のまま。変えるのは、まだ作業(計測データ・記録)が無いフォームだけ
    folder = current["data_folder"]
    if data_folder and data_folder.strip() and data_folder.strip() != folder:
        folder = _clean_folder(conn, data_folder, form_id)
        if conn.execute("SELECT 1 FROM sessions WHERE form_id = ?", (form_id,)).fetchone():
            raise Conflict("作業の記録があるフォームは、保存先のフォルダを変えられません(計測のデータが、今のフォルダにあるため)")
    conn.execute("UPDATE forms SET name = ?, data_folder = ?, updated_at = ? WHERE id = ?", (name, folder, now_text(), form_id))
    _put_features(conn, form_id, before_ids, after_ids)
    return get_form(conn, form_id)


def delete_form(conn: sqlite3.Connection, form_id: int) -> dict:
    # 1. 計測中・入力待ちの作業があるフォームは、消せない
    form = get_form(conn, form_id)
    active = conn.execute(
        f"SELECT COUNT(*) FROM sessions WHERE form_id = ? AND status IN ({','.join('?' * len(ACTIVE_STATUSES))})",
        (form_id, *ACTIVE_STATUSES)).fetchone()[0]
    if active:
        raise Conflict(f"「{form['name']}」は、いま作業中なので、削除できません。先に、作業を終えるか中止してください")
    # 2. 消す(そのフォームの作業と答えは、データベースから消える。ml/data/ のフォルダのファイルは、消さない)
    conn.execute("DELETE FROM forms WHERE id = ?", (form_id,))
    return {"deleted": form_id}

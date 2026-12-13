"""特徴量(フォームに入れる1つの項目)の作成・編集・削除・一覧

特徴量は、アプリで決め打ちせず、ユーザーが、その場で自由に作る。名前・説明・答え方の種類(5段階 / 数値 / 選択肢 / 自由記述)を決めるだけ。
"""
import json
import sqlite3

from functions.api_list_loader import feature_kind_names
from functions.database import now_text
from functions.errors import Conflict, Invalid, NotFound

NAME_MAX, DESCRIPTION_MAX, UNIT_MAX, OPTION_MAX = 40, 200, 10, 40
OPTIONS_MIN, OPTIONS_MAX = 2, 10
SCALE_LEVELS, SCALE_LABEL_MAX = 5, 80               # 5段階の、数字ごとの目安(任意): 1〜5の5つとも入れるか、全部空にする


def _row_to_feature(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"], "name": row["name"], "description": row["description"], "kind": row["kind"],
        "options": json.loads(row["options"]), "min_value": row["min_value"], "max_value": row["max_value"],
        "unit": row["unit"], "form_count": row["form_count"] if "form_count" in row.keys() else 0,
        "created_at": row["created_at"], "updated_at": row["updated_at"],
    }


def clean_feature(data: dict) -> dict:
    """送られた特徴量を検査して、種類に関係ない値は消した形にする(おかしければ Invalid)"""
    # 1. 名前・説明・種類
    name = data["name"].strip()
    if not name or len(name) > NAME_MAX:
        raise Invalid(f"名前は、1〜{NAME_MAX}文字で入力してください")
    description = data["description"].strip()
    if len(description) > DESCRIPTION_MAX:
        raise Invalid(f"説明は、{DESCRIPTION_MAX}文字までにしてください")
    kind = data["kind"]
    if kind not in feature_kind_names():
        raise Invalid(f"種類は、{' / '.join(feature_kind_names())} のどれかにしてください")
    cleaned = {"name": name, "description": description, "kind": kind, "options": [], "min_value": None, "max_value": None, "unit": ""}

    # 2. 種類ごとの値(関係ない値は、入れない)
    if kind == "choice":
        options = [option.strip() for option in data["options"]]
        if any(not option or len(option) > OPTION_MAX for option in options):
            raise Invalid(f"選択肢は、1〜{OPTION_MAX}文字で入力してください(空の選択肢は、消してください)")
        if len(set(options)) != len(options):
            raise Invalid("同じ選択肢が、2つあります")
        if not OPTIONS_MIN <= len(options) <= OPTIONS_MAX:
            raise Invalid(f"選択肢は、{OPTIONS_MIN}〜{OPTIONS_MAX}個にしてください")
        cleaned["options"] = options
    elif kind == "scale":                              # 5段階: 数字ごとの目安を、options に5つ(1〜5の順)入れられる。使わないなら、空
        labels = [label.strip() for label in data["options"]]
        if labels and (len(labels) != SCALE_LEVELS or any(not label or len(label) > SCALE_LABEL_MAX for label in labels)):
            raise Invalid(f"数字ごとの目安は、1〜{SCALE_LEVELS}の{SCALE_LEVELS}つとも、1〜{SCALE_LABEL_MAX}文字で入力してください(使わないなら、全部空にしてください)")
        cleaned["options"] = labels
    elif kind == "number":
        minimum, maximum = data["min_value"], data["max_value"]
        if minimum is not None and maximum is not None and minimum > maximum:
            raise Invalid("最小は、最大以下にしてください")
        unit = data["unit"].strip()
        if len(unit) > UNIT_MAX:
            raise Invalid(f"単位は、{UNIT_MAX}文字までにしてください")
        cleaned.update(min_value=minimum, max_value=maximum, unit=unit)
    return cleaned


_SELECT = """SELECT f.*, (SELECT COUNT(DISTINCT ff.form_id) FROM form_features ff WHERE ff.feature_id = f.id) AS form_count FROM features f"""


def list_features(conn: sqlite3.Connection) -> list:
    return [_row_to_feature(row) for row in conn.execute(f"{_SELECT} ORDER BY f.id")]


def get_feature(conn: sqlite3.Connection, feature_id: int) -> dict:
    row = conn.execute(f"{_SELECT} WHERE f.id = ?", (feature_id,)).fetchone()
    if row is None:
        raise NotFound(f"特徴量が見つかりません: {feature_id}")
    return _row_to_feature(row)


def _check_name_is_free(conn: sqlite3.Connection, name: str, own_id: int = None) -> None:
    row = conn.execute("SELECT id FROM features WHERE name = ?", (name,)).fetchone()
    if row is not None and row["id"] != own_id:
        raise Conflict(f"同じ名前の特徴量が、すでにあります: {name}")


def create_feature(conn: sqlite3.Connection, data: dict) -> dict:
    cleaned = clean_feature(data)
    _check_name_is_free(conn, cleaned["name"])
    now = now_text()
    cursor = conn.execute(
        "INSERT INTO features (name, description, kind, options, min_value, max_value, unit, created_at, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (cleaned["name"], cleaned["description"], cleaned["kind"], json.dumps(cleaned["options"], ensure_ascii=False),
         cleaned["min_value"], cleaned["max_value"], cleaned["unit"], now, now))
    return get_feature(conn, cursor.lastrowid)


def update_feature(conn: sqlite3.Connection, feature_id: int, data: dict) -> dict:
    get_feature(conn, feature_id)                      # 無ければ NotFound
    cleaned = clean_feature(data)
    _check_name_is_free(conn, cleaned["name"], own_id=feature_id)
    conn.execute(
        "UPDATE features SET name=?, description=?, kind=?, options=?, min_value=?, max_value=?, unit=?, updated_at=? WHERE id=?",
        (cleaned["name"], cleaned["description"], cleaned["kind"], json.dumps(cleaned["options"], ensure_ascii=False),
         cleaned["min_value"], cleaned["max_value"], cleaned["unit"], now_text(), feature_id))
    return get_feature(conn, feature_id)


def delete_feature(conn: sqlite3.Connection, feature_id: int) -> dict:
    # 1. フォームで使われている特徴量は、消せない(どのフォームか、名前で知らせる)
    feature = get_feature(conn, feature_id)
    forms = [row["name"] for row in conn.execute(
        "SELECT DISTINCT f.name FROM forms f JOIN form_features ff ON ff.form_id = f.id WHERE ff.feature_id = ? ORDER BY f.id", (feature_id,))]
    if forms:
        raise Conflict(f"「{feature['name']}」は、フォームで使われているので、削除できません(使っているフォーム: {'、'.join(forms)})")
    conn.execute("DELETE FROM features WHERE id = ?", (feature_id,))
    return {"deleted": feature_id}

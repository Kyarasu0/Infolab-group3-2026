"""フォームの定義を、ファイル(JSON)にして共有する(git で管理して、pull すれば、他の人も、取り込める)

フォーム・特徴量・利用者は、各自のパソコンのデータベースに入っていて、git では共有されない。
そこで、フォームの定義(特徴量と、開始前・終了後アンケートの並び、保存先)を、forms/<保存先>.json に書き出し、
他の人は、画面の「共有されているフォーム」から、取り込む。

  書き出し: 画面の「共有用に書き出す」(フォームの編集画面)→ forms/<保存先>.json
  取り込み: 特徴量は、名前で突き合わせる。同じ名前で、定義が同じなら、使い回す。定義が違えば、取り込まずに理由を出す
            (名前が違うと、あとで、データをまとめるときに、列が合わなくなるため)。
"""
import json
import re
import sqlite3

from functions import backend_settings, feature_service, form_service
from functions.errors import Conflict, Invalid, NotFound

FORMAT, VERSION = "data-hub-2-form", 1
FILE_NAME = re.compile(r"^[A-Za-z0-9_-]{1,60}\.json$")
IDENTITY_KEYS = ("kind", "options", "min_value", "max_value", "unit")          # 特徴量が「同じ」かを決める項目(説明は、違ってもよい)


def _feature_definition(feature: dict) -> dict:
    return {key: feature[key] for key in ("name", "description", "kind", "options", "min_value", "max_value", "unit")}


def build_definition(conn: sqlite3.Connection, form_id: int) -> dict:
    """フォームから、共有するための定義(dict)を作る"""
    form = form_service.get_form(conn, form_id)
    used = {}
    for feature in form["before_features"] + form["after_features"]:
        used.setdefault(feature["name"], feature)
    return {
        "format": FORMAT, "version": VERSION,
        "form": {"name": form["name"], "data_folder": form["data_folder"],
                 "before": [feature["name"] for feature in form["before_features"]],
                 "after": [feature["name"] for feature in form["after_features"]]},
        "features": [_feature_definition(feature) for feature in used.values()],
    }


def export_form(conn: sqlite3.Connection, form_id: int) -> dict:
    """定義を、forms/<保存先>.json に書き出す(同じ名前のファイルがあれば、置き換える)。書いたファイルの名前と、定義を返す"""
    definition = build_definition(conn, form_id)
    file_name = f"{definition['form']['data_folder']}.json"
    backend_settings.SHARED_FORMS_DIR.mkdir(parents=True, exist_ok=True)
    (backend_settings.SHARED_FORMS_DIR / file_name).write_text(
        json.dumps(definition, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"file": file_name, "path": f"data-hub-2/forms/{file_name}", "definition": definition}


def _parse(text: str) -> dict:
    """共有ファイルの中身を検査して、定義(dict)にする(おかしければ Invalid)"""
    try:
        definition = json.loads(text)
        assert definition["format"] == FORMAT and definition["version"] == VERSION
        form, features = definition["form"], definition["features"]
        name, folder, before, after = form["name"], form["data_folder"], form["before"], form["after"]
        assert isinstance(features, list) and isinstance(before, list) and isinstance(after, list)
    except (ValueError, KeyError, TypeError, AssertionError):
        raise Invalid("フォームの共有ファイルの形が、正しくありません(このアプリで書き出したファイルを使ってください)")

    # 特徴量は、書き出したときと同じ検査(種類・選択肢・長さ)を通す
    cleaned, names = [], set()
    for feature in features:
        try:
            item = feature_service.clean_feature({"name": feature["name"], "description": feature.get("description", ""), "kind": feature["kind"],
                                                  "options": feature.get("options", []), "min_value": feature.get("min_value"),
                                                  "max_value": feature.get("max_value"), "unit": feature.get("unit", "")})
        except (KeyError, TypeError, AttributeError):
            raise Invalid("フォームの共有ファイルの、特徴量の形が、正しくありません")
        if item["name"] in names:
            raise Invalid(f"共有ファイルに、同じ名前の特徴量が2つあります: {item['name']}")
        names.add(item["name"])
        cleaned.append(item)
    missing = [feature_name for feature_name in before + after if feature_name not in names]
    if missing:
        raise Invalid(f"共有ファイルの、アンケートに入っている特徴量が、定義にありません: {', '.join(map(str, missing))}")
    if not before and not after:
        raise Invalid("共有ファイルの、開始前アンケートか終了後アンケートに、特徴量が必要です")
    return {"form": {"name": str(name).strip(), "data_folder": str(folder).strip(), "before": list(before), "after": list(after)}, "features": cleaned}


def _same(local_feature: dict, shared_feature: dict) -> bool:
    keys = [key for key in IDENTITY_KEYS if not (key == "options" and local_feature["kind"] == "scale")]      # 5段階の、数字ごとの目安(options)は、説明と同じで、違ってもよい
    return all(local_feature[key] == shared_feature[key] for key in keys)


def _plan(conn: sqlite3.Connection, definition: dict) -> tuple:
    """取り込んだらどうなるか: ("new" | "imported" | "conflict", 理由)"""
    # 1. 特徴量: 同じ名前があれば、定義が同じことが、条件
    local = {feature["name"]: feature for feature in feature_service.list_features(conn)}
    for shared in definition["features"]:
        if shared["name"] in local and not _same(local[shared["name"]], shared):
            return "conflict", f"特徴量「{shared['name']}」が、すでにありますが、定義(種類・選択肢・範囲・単位)が違います。そろえるか、どちらかの名前を変えてください"

    # 2. フォーム: 同じ名前か保存先があれば、同じフォームのとき(中身も同じ)だけ「取り込み済み」
    form = definition["form"]
    rows = conn.execute("SELECT * FROM forms WHERE name = ? OR data_folder = ?", (form["name"], form["data_folder"])).fetchall()
    if not rows:
        return "new", ""
    if len(rows) == 1 and rows[0]["name"] == form["name"] and rows[0]["data_folder"] == form["data_folder"]:
        current = form_service.get_form(conn, rows[0]["id"])
        if ([f["name"] for f in current["before_features"]] == form["before"]
                and [f["name"] for f in current["after_features"]] == form["after"]):
            return "imported", ""
    return "conflict", f"同じ名前か保存先のフォームが、すでにあります(名前: {form['name']}、保存先: {form['data_folder']})"


def list_templates(conn: sqlite3.Connection) -> list:
    """共有されているフォーム(forms/*.json)と、取り込めるか"""
    folder = backend_settings.SHARED_FORMS_DIR
    templates = []
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        entry = {"file": path.name, "name": path.stem, "data_folder": "", "before_count": 0, "after_count": 0, "status": "invalid", "reason": ""}
        try:
            definition = _parse(path.read_text(encoding="utf-8"))
        except (Invalid, OSError) as error:
            entry["reason"] = error.message if isinstance(error, Invalid) else f"読めません: {error}"
        else:
            status, reason = _plan(conn, definition)
            entry.update(name=definition["form"]["name"], data_folder=definition["form"]["data_folder"], status=status, reason=reason,
                         before_count=len(definition["form"]["before"]), after_count=len(definition["form"]["after"]))
        templates.append(entry)
    return templates


def import_template(conn: sqlite3.Connection, file_name: str) -> dict:
    """共有ファイルから、特徴量(無いもの)と、フォームを作る。すでに同じものがあれば、何もせず、そのフォームを返す"""
    if not FILE_NAME.match(file_name):
        raise Invalid("共有ファイルの名前は、英数字と - _ で、.json で終わるものにしてください")
    path = backend_settings.SHARED_FORMS_DIR / file_name
    if not path.is_file():
        raise NotFound(f"共有されているフォームが見つかりません: {file_name}")
    definition = _parse(path.read_text(encoding="utf-8"))
    status, reason = _plan(conn, definition)
    if status == "conflict":
        raise Conflict(reason)

    form = definition["form"]
    if status == "imported":
        return form_service.get_form(conn, conn.execute("SELECT id FROM forms WHERE name = ?", (form["name"],)).fetchone()["id"])
    ids = {feature["name"]: feature["id"] for feature in feature_service.list_features(conn)}
    for shared in definition["features"]:
        if shared["name"] not in ids:
            ids[shared["name"]] = feature_service.create_feature(conn, shared)["id"]
    return form_service.create_form(conn, form["name"], form["data_folder"], [ids[n] for n in form["before"]], [ids[n] for n in form["after"]])

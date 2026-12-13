"""フォームを、ファイル(JSON)にして、git で共有する(書き出し・一覧・取り込み)"""
import json

import pytest

from functions import backend_settings
from tests.conftest import make_feature, make_form


@pytest.fixture
def sushida(client):
    """寿司打のフォーム(数値と自由記述。終了後アンケートだけ)"""
    ids = [make_feature(client, "正しく打ったキーの数", "number", unit="回", description="リザルトに出る")["id"],
           make_feature(client, "ミスタイプ数", "number", unit="回")["id"],
           make_feature(client, "状況(疲労)", "text", description="疲労の理由")["id"]]
    return make_form(client, "寿司打 Version1", before=None, after=ids, data_folder="sushida-version1")


def _export(client, form):
    response = client.post(f"/api/forms/{form['id']}/export")
    assert response.status_code == 200, response.text
    return response.json()


def _use_empty_database(tmp_path, monkeypatch):
    """別の人のパソコン(空のデータベース)に切り替える"""
    monkeypatch.setattr(backend_settings, "DB_PATH", tmp_path / "other-person.db")


def test_書き出すと_forms_に_保存先の名前のJSONができる(client, sushida, tmp_path):
    result = _export(client, sushida)
    assert result["file"] == "sushida-version1.json" and result["path"] == "data-hub-2/forms/sushida-version1.json"
    saved = json.loads((tmp_path / "shared-forms" / "sushida-version1.json").read_text(encoding="utf-8"))
    assert saved == result["definition"] and saved["format"] == "data-hub-2-form"
    assert saved["form"] == {"name": "寿司打 Version1", "data_folder": "sushida-version1", "before": [],
                             "after": ["正しく打ったキーの数", "ミスタイプ数", "状況(疲労)"]}
    assert [f["name"] for f in saved["features"]] == ["正しく打ったキーの数", "ミスタイプ数", "状況(疲労)"]
    assert saved["features"][0]["unit"] == "回" and saved["features"][0]["description"] == "リザルトに出る"
    assert "id" not in saved["features"][0] and "created_at" not in saved["features"][0]                      # 各自のDBの値は、入れない


def test_同じ特徴量を両方のアンケートに入れても_特徴量の定義は1つだけ書き出す(client):
    feature = make_feature(client, "疲労")["id"]
    form = make_form(client, "両方", before=[feature], after=[feature], data_folder="both")
    definition = _export(client, form)["definition"]
    assert [f["name"] for f in definition["features"]] == ["疲労"] and definition["form"]["before"] == definition["form"]["after"] == ["疲労"]


def test_別の人のパソコンで_一覧に出て_取り込める(client, sushida, tmp_path, monkeypatch):
    _export(client, sushida)
    _use_empty_database(tmp_path, monkeypatch)
    templates = client.get("/api/form-templates").json()
    assert templates == [{"file": "sushida-version1.json", "name": "寿司打 Version1", "data_folder": "sushida-version1",
                          "before_count": 0, "after_count": 3, "status": "new", "reason": ""}]

    imported = client.post("/api/form-templates/sushida-version1.json/import").json()
    assert imported["name"] == "寿司打 Version1" and imported["data_folder"] == "sushida-version1"
    assert [(f["name"], f["kind"], f["unit"]) for f in imported["after_features"]] == [("正しく打ったキーの数", "number", "回"), ("ミスタイプ数", "number", "回"), ("状況(疲労)", "text", "")]
    assert len(client.get("/api/features").json()) == 3 and len(client.get("/api/forms").json()) == 1
    assert client.get("/api/form-templates").json()[0]["status"] == "imported"


def test_取り込みは何度やっても同じ_重複しない(client, sushida, tmp_path, monkeypatch):
    _export(client, sushida)
    _use_empty_database(tmp_path, monkeypatch)
    first = client.post("/api/form-templates/sushida-version1.json/import").json()
    again = client.post("/api/form-templates/sushida-version1.json/import")
    assert again.status_code == 200 and again.json()["id"] == first["id"]
    assert len(client.get("/api/features").json()) == 3 and len(client.get("/api/forms").json()) == 1


def test_自分が書き出したフォームは_取り込み済みと出る(client, sushida):
    _export(client, sushida)
    assert client.get("/api/form-templates").json()[0]["status"] == "imported"


def test_同じ名前で定義が同じ特徴量は使い回し_足りないものだけ作る(client, sushida, tmp_path, monkeypatch):
    _export(client, sushida)
    _use_empty_database(tmp_path, monkeypatch)
    existing = make_feature(client, "ミスタイプ数", "number", unit="回", description="説明は違ってもよい")
    imported = client.post("/api/form-templates/sushida-version1.json/import").json()
    assert imported["after_features"][1]["id"] == existing["id"]                       # 使い回した
    assert len(client.get("/api/features").json()) == 3


def test_5段階は_数字ごとの目安が違っても_同じ特徴量として使い回す(client, tmp_path, monkeypatch):
    scale = make_feature(client, "疲労", "scale", options=["1です", "2です", "3です", "4です", "5です"])
    _export(client, make_form(client, "フォームB", after=[scale["id"]], data_folder="form-b"))
    _use_empty_database(tmp_path, monkeypatch)
    mine = make_feature(client, "疲労", "scale", options=["自分の1", "自分の2", "自分の3", "自分の4", "自分の5"])
    imported = client.post("/api/form-templates/form-b.json/import").json()
    assert imported["after_features"][0]["id"] == mine["id"]                           # 使い回した(自分の目安のまま)
    assert client.get("/api/features").json()[0]["options"][0] == "自分の1"


def test_同じ名前で定義が違う特徴量があると_取り込めず理由を出す(client, sushida, tmp_path, monkeypatch):
    _export(client, sushida)
    _use_empty_database(tmp_path, monkeypatch)
    make_feature(client, "ミスタイプ数", "scale")                                       # 種類が違う
    template = client.get("/api/form-templates").json()[0]
    assert template["status"] == "conflict" and "ミスタイプ数" in template["reason"]
    response = client.post("/api/form-templates/sushida-version1.json/import")
    assert response.status_code == 409 and "ミスタイプ数" in response.json()["detail"]
    assert client.get("/api/forms").json() == [] and len(client.get("/api/features").json()) == 1       # 何も作られていない


def test_同じ名前か保存先の別のフォームがあると取り込めない(client, sushida, tmp_path, monkeypatch):
    _export(client, sushida)
    _use_empty_database(tmp_path, monkeypatch)
    other = make_feature(client, "別の特徴量")["id"]
    make_form(client, "別のフォーム", before=None, after=[other], data_folder="sushida-version1")      # 保存先が同じ
    assert client.post("/api/form-templates/sushida-version1.json/import").status_code == 409
    assert client.get("/api/form-templates").json()[0]["status"] == "conflict"


def test_おかしな共有ファイルは_invalidと出し_取り込めない(client, tmp_path):
    folder = tmp_path / "shared-forms"
    folder.mkdir()
    (folder / "broken.json").write_text("{ここは JSON ではない", encoding="utf-8")
    (folder / "wrong.json").write_text(json.dumps({"format": "other", "version": 1}), encoding="utf-8")
    (folder / "missing.json").write_text(json.dumps({"format": "data-hub-2-form", "version": 1, "features": [],
                                                      "form": {"name": "a", "data_folder": "a", "before": ["無い特徴量"], "after": []}}), encoding="utf-8")
    (folder / "badkind.json").write_text(json.dumps({"format": "data-hub-2-form", "version": 1, "form": {"name": "a", "data_folder": "a", "before": ["x"], "after": []},
                                                      "features": [{"name": "x", "kind": "unknown"}]}), encoding="utf-8")
    templates = {t["file"]: t for t in client.get("/api/form-templates").json()}
    assert {name: t["status"] for name, t in templates.items()} == {"broken.json": "invalid", "wrong.json": "invalid", "missing.json": "invalid", "badkind.json": "invalid"}
    assert "無い特徴量" in templates["missing.json"]["reason"]
    for name in templates:
        assert client.post(f"/api/form-templates/{name}/import").status_code == 422


@pytest.mark.parametrize("name", ["../secret.json", "a.txt", "a b.json", "x" * 70 + ".json", ".json"])
def test_危ないファイル名は断る(client, name):
    assert client.post(f"/api/form-templates/{name}/import").status_code in (404, 405, 422)


def test_無い共有ファイルは404_共有ファイルが1つも無ければ空の一覧(client):
    assert client.get("/api/form-templates").json() == []
    assert client.post("/api/form-templates/none.json/import").status_code == 404


def test_無いフォームは書き出せない(client):
    assert client.post("/api/forms/99/export").status_code == 404

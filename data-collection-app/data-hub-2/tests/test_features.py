"""特徴量(フォームに入れる1つの項目)"""
import pytest

from tests.conftest import make_feature, make_form


def test_特徴量を作り_一覧で読め_編集し_削除できる(client):
    created = make_feature(client, "速さ", "scale", description="打つ速さの自己評価")
    assert created["kind"] == "scale" and created["form_count"] == 0 and created["options"] == []
    assert [feature["name"] for feature in client.get("/api/features").json()] == ["速さ"]

    edited = client.put(f"/api/features/{created['id']}", json={"name": "強さ", "kind": "number", "min_value": 0, "max_value": 10, "unit": "点"}).json()
    assert (edited["name"], edited["kind"], edited["min_value"], edited["max_value"], edited["unit"]) == ("強さ", "number", 0, 10, "点")
    assert client.delete(f"/api/features/{created['id']}").json() == {"deleted": created["id"]}
    assert client.get("/api/features").json() == []


def test_4つの種類を作れる_種類に関係ない値は入らない(client):
    assert make_feature(client, "a", "scale", min_value=1, unit="z")["options"] == []
    choice = make_feature(client, "b", "choice", options=["文章", "コード"], unit="z")
    assert choice["options"] == ["文章", "コード"] and choice["unit"] == "" and choice["min_value"] is None
    number = make_feature(client, "c", "number", min_value=0, max_value=24, unit="時間", options=["x", "y"])
    assert number["options"] == [] and number["unit"] == "時間"
    assert make_feature(client, "d", "text")["kind"] == "text"


def test_5段階は_数字ごとの目安を5つ入れられる_使わないなら空(client):
    labels = ["絶好調", "少し疲れた", "普通", "かなり疲れた", "息切れするほど"]
    scale = make_feature(client, "疲労", "scale", options=[f" {label} " for label in labels])
    assert scale["options"] == labels                                                      # 前後の空白は消える
    edited = client.put(f"/api/features/{scale['id']}", json={"name": "疲労", "kind": "scale", "options": []}).json()
    assert edited["options"] == []                                                         # 全部空にすれば、使わない
    assert client.put(f"/api/features/{scale['id']}", json={"name": "疲労", "kind": "choice", "options": ["あ", "い"]}).json()["options"] == ["あ", "い"]


@pytest.mark.parametrize("options", [["a", "b"], ["a", "b", "c", "d", "e", "f"], ["a", "b", "c", "d", ""], ["a", "b", "c", "d", "x" * 81]])
def test_5段階の目安は_5つとも80文字以内で入れないと断る(client, options):
    response = client.post("/api/features", json={"name": "疲労", "kind": "scale", "options": options})
    assert response.status_code == 422 and "目安" in response.json()["detail"]


@pytest.mark.parametrize("body", [
    {"name": "  ", "kind": "scale"},
    {"name": "x" * 41, "kind": "scale"},
    {"name": "a", "kind": "unknown"},
    {"name": "a", "kind": "choice", "options": ["一つだけ"]},
    {"name": "a", "kind": "choice", "options": ["同じ", "同じ"]},
    {"name": "a", "kind": "choice", "options": ["あ", ""]},
    {"name": "a", "kind": "choice", "options": [str(i) for i in range(11)]},
    {"name": "a", "kind": "number", "min_value": 5, "max_value": 1},
    {"name": "a", "kind": "number", "unit": "x" * 11},
    {"name": "a", "kind": "scale", "description": "x" * 201},
])
def test_おかしな特徴量は日本語の理由で断る(client, body):
    response = client.post("/api/features", json=body)
    assert response.status_code == 422 and isinstance(response.json()["detail"], str)


def test_同じ名前の特徴量は作れない_自分の名前のままなら編集できる(client):
    first = make_feature(client, "速さ")
    assert client.post("/api/features", json={"name": "速さ", "kind": "text"}).status_code == 409
    second = make_feature(client, "強さ")
    assert client.put(f"/api/features/{second['id']}", json={"name": "速さ", "kind": "text"}).status_code == 409
    assert client.put(f"/api/features/{first['id']}", json={"name": "速さ", "kind": "text"}).status_code == 200


def test_フォームで使われている特徴量は消せず_理由にフォーム名が出る(client):
    feature = make_feature(client, "速さ")
    form = make_form(client, "朝のフォーム", before=[feature["id"]], after=None)
    assert client.get("/api/features").json()[0]["form_count"] == 1
    response = client.delete(f"/api/features/{feature['id']}")
    assert response.status_code == 409 and "朝のフォーム" in response.json()["detail"]
    client.delete(f"/api/forms/{form['id']}")
    assert client.delete(f"/api/features/{feature['id']}").status_code == 200


def test_無い特徴量は404(client):
    assert client.put("/api/features/99", json={"name": "a", "kind": "text"}).status_code == 404
    assert client.delete("/api/features/99").status_code == 404

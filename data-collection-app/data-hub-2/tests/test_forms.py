"""フォーム(開始前アンケートと終了後アンケートに、特徴量を、順に入れたもの)"""
import pytest

from tests.conftest import make_feature, make_form


def _names(features):
    return [feature["name"] for feature in features]


def test_2つのアンケートに入れた順にフォームができ_編集で並びを変えられる(client):
    speed, strength, memo = (make_feature(client, name, kind)["id"] for name, kind in (("速さ", "scale"), ("強さ", "scale"), ("メモ", "text")))
    form = make_form(client, "測定A", before=[strength, speed], after=[memo])
    assert _names(form["before_features"]) == ["強さ", "速さ"] and _names(form["after_features"]) == ["メモ"] and form["record_count"] == 0

    edited = client.put(f"/api/forms/{form['id']}", json={"name": "測定B", "before_feature_ids": [speed], "after_feature_ids": [memo, strength]}).json()
    assert edited["name"] == "測定B" and _names(edited["before_features"]) == ["速さ"] and _names(edited["after_features"]) == ["メモ", "強さ"]
    assert [item["name"] for item in client.get("/api/forms").json()] == ["測定B"]


def test_どちらかのアンケートだけでもよく_両方空は断る(client):
    feature = make_feature(client)["id"]
    assert make_form(client, "開始前だけ", before=[feature], after=None)["after_features"] == []
    assert make_form(client, "終了後だけ", before=None, after=[feature])["before_features"] == []
    response = client.post("/api/forms", json={"name": "空", "before_feature_ids": [], "after_feature_ids": []})
    assert response.status_code == 422 and "特徴量" in response.json()["detail"]


def test_同じ特徴量を_両方のアンケートに入れてよいが_同じアンケートに2回は入れられない(client):
    feature = make_feature(client, "疲労")["id"]
    both = make_form(client, "両方", before=[feature], after=[feature])
    assert _names(both["before_features"]) == _names(both["after_features"]) == ["疲労"]
    assert client.get("/api/features").json()[0]["form_count"] == 1                          # 両方に入れても、使っているフォームは1つ
    assert client.post("/api/forms", json={"name": "重複", "before_feature_ids": [feature, feature], "after_feature_ids": []}).status_code == 422
    assert client.post("/api/forms", json={"name": "重複2", "before_feature_ids": [], "after_feature_ids": [feature, feature]}).status_code == 422


def test_おかしなフォームは断る(client):
    feature = make_feature(client)["id"]
    cases = [({"name": "", "after_feature_ids": [feature]}, 422), ({"name": "a", "after_feature_ids": [999]}, 422),
             ({"name": "a", "before_feature_ids": [999]}, 422), ({"name": "x" * 41, "after_feature_ids": [feature]}, 422)]
    for body, status in cases:
        assert client.post("/api/forms", json=body).status_code == status, body
    make_form(client, "同名", after=[feature])
    assert client.post("/api/forms", json={"name": "同名", "after_feature_ids": [feature]}).status_code == 409


def test_保存先のフォルダは_フォームごとに違い_省略するとform_idになる(client):
    feature = make_feature(client)["id"]
    first, second = make_form(client, "一つ目", after=[feature]), make_form(client, "二つ目", after=[feature], data_folder="my-form")
    assert first["data_folder"] == f"form-{first['id']}" and second["data_folder"] == "my-form"
    assert client.post("/api/forms", json={"name": "三つ目", "data_folder": "my-form", "after_feature_ids": [feature]}).status_code == 409
    for bad in ["日本語", "a b", "a/b", "../x", "x" * 41]:
        assert client.post("/api/forms", json={"name": "四つ目", "data_folder": bad, "after_feature_ids": [feature]}).status_code == 422, bad


def test_保存先のフォルダは_作業の記録が無いうちだけ変えられる(client):
    feature = make_feature(client)["id"]
    form = make_form(client, "変える", after=None, before=[feature], data_folder="old")
    changed = client.put(f"/api/forms/{form['id']}", json={"name": "変える", "data_folder": "new", "before_feature_ids": [feature]}).json()
    assert changed["data_folder"] == "new"
    kept = client.put(f"/api/forms/{form['id']}", json={"name": "変える", "before_feature_ids": [feature]}).json()      # 省略すれば、そのまま
    assert kept["data_folder"] == "new"
    client.post("/api/users", json={"user_id": "tester"})
    session = client.post("/api/sessions", json={"form_id": form["id"], "user_id": "tester", "before_values": {str(feature): 3}}).json()
    client.post(f"/api/sessions/{session['id']}/end")
    response = client.put(f"/api/forms/{form['id']}", json={"name": "変える", "data_folder": "again", "before_feature_ids": [feature]})
    assert response.status_code == 409 and "保存先" in response.json()["detail"]


def test_フォームを消しても特徴量は残り_無いフォームは404(client):
    feature = make_feature(client)["id"]
    form = make_form(client, "消す", after=[feature])
    assert client.delete(f"/api/forms/{form['id']}").json() == {"deleted": form["id"]}
    assert client.get("/api/features").json()[0]["form_count"] == 0
    assert client.delete(f"/api/forms/{form['id']}").status_code == 404
    assert client.put("/api/forms/99", json={"name": "a", "after_feature_ids": [feature]}).status_code == 404

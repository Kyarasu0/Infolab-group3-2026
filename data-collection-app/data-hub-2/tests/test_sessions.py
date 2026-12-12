"""作業の流れ: 開始前アンケート → スタート → 計測中 → 作業終わり → 終了後アンケート → 記録(計測を動かさない PC)"""
import json
import os

import pytest

from tests.conftest import make_feature, make_form, make_user


@pytest.fixture
def setup(client):
    """疲労を開始前と終了後の両方に、残りは終了後に入れたフォーム"""
    ids = {
        "fatigue": make_feature(client, "疲労", "scale")["id"],
        "sleep": make_feature(client, "睡眠", "number", min_value=0, max_value=24, unit="時間")["id"],
        "kind": make_feature(client, "作業", "choice", options=["文章", "コード"])["id"],
        "memo": make_feature(client, "メモ", "text")["id"],
    }
    form = make_form(client, "全部入り", before=[ids["fatigue"], ids["sleep"]], after=[ids["fatigue"], ids["kind"], ids["memo"]], data_folder="all-in")
    return form["id"], ids


def _start(client, form_id, before=None, **body):
    """スタートする(利用者は、まだ登録されていなければ、登録してから。既定は tester)"""
    body.setdefault("user_id", "tester")
    client.post("/api/users", json={"user_id": body["user_id"], "display_name": "テスト"})
    return client.post("/api/sessions", json={"form_id": form_id, "before_values": before or {}, **body})


def _before(ids, **changes):
    values = {str(ids["fatigue"]): 2, str(ids["sleep"]): 6.5}
    values.update({str(ids[key]): value for key, value in changes.items()})
    return values


def _after(ids, **changes):
    values = {str(ids["fatigue"]): 4, str(ids["kind"]): "コード", str(ids["memo"]): "  よく集中できた  "}
    values.update({str(ids[key]): value for key, value in changes.items()})
    return {"values": values}


def test_開始前から終了後までの一連の流れ_同じ特徴量は開始前と終了後で別々に記録される(client, setup, tmp_path):
    form_id, ids = setup
    started = _start(client, form_id, _before(ids)).json()
    assert started["status"] == "measuring" and started["collect_enabled"] is False and started["user_id"] == "tester" and started["user_display_name"] == "テスト"
    assert started["data_folder"] == "all-in" and [v["name"] for v in started["before_values"]] == ["疲労(開始前)", "睡眠(開始前)"]
    assert [f["name"] for f in started["before_features"]] == ["疲労", "睡眠"] and [f["name"] for f in started["after_features"]] == ["疲労", "作業", "メモ"]
    assert client.get("/api/sessions/active").json()["id"] == started["id"]

    ended = client.post(f"/api/sessions/{started['id']}/end").json()
    assert ended["status"] == "answering" and ended["ended_at"] is not None

    record = client.post(f"/api/sessions/{started['id']}/answers", json=_after(ids)).json()
    assert [(v["name"], v["phase"], v["value"]) for v in record["values"]] == [
        ("疲労(開始前)", "before", 2), ("睡眠(開始前)", "before", 6.5), ("疲労(終了後)", "after", 4), ("作業(終了後)", "after", "コード"), ("メモ(終了後)", "after", "よく集中できた")]
    assert record["values"][0]["base_name"] == "疲労" and record["values"][1]["unit"] == "時間" and record["data_folder"] == "all-in"
    assert client.get("/api/sessions/active").json() is None
    assert [item["id"] for item in client.get(f"/api/forms/{form_id}/answers").json()] == [started["id"]]
    assert client.get("/api/forms").json()[0]["record_count"] == 1

    # ml/data/<フォルダ>/sessions.json にも、書き出される(計測のデータと同じフォルダ)
    exported = json.loads((tmp_path / "ml-data" / "all-in" / "sessions.json").read_text(encoding="utf-8"))
    assert exported["form"] == "全部入り" and exported["data_folder"] == "all-in" and len(exported["sessions"]) == 1
    assert exported["sessions"][0]["answers"] == {"疲労(開始前)": 2, "睡眠(開始前)": 6.5, "疲労(終了後)": 4, "作業(終了後)": "コード", "メモ(終了後)": "よく集中できた"}


def test_開始前アンケートだけのフォームは_作業終わりで記録して終わる(client):
    feature = make_feature(client, "疲労")["id"]
    form = make_form(client, "開始前だけ", before=[feature], after=None)
    session = _start(client, form["id"], {str(feature): 3}).json()
    ended = client.post(f"/api/sessions/{session['id']}/end").json()
    assert ended["status"] == "done" and client.get("/api/sessions/active").json() is None
    records = client.get(f"/api/forms/{form['id']}/answers").json()
    assert [v["name"] for v in records[0]["values"]] == ["疲労(開始前)"]
    assert client.post(f"/api/sessions/{session['id']}/answers", json={"values": {}}).status_code == 409


def test_終了後アンケートだけのフォームは_開始前の答えなしでスタートできる(client):
    feature = make_feature(client, "疲労")["id"]
    form = make_form(client, "終了後だけ", before=None, after=[feature])
    session = _start(client, form["id"]).json()
    assert session["before_values"] == [] and session["before_features"] == []
    client.post(f"/api/sessions/{session['id']}/end")
    record = client.post(f"/api/sessions/{session['id']}/answers", json={"values": {str(feature): 5}}).json()
    assert [(v["name"], v["value"]) for v in record["values"]] == [("疲労(終了後)", 5)]
    assert _start(client, form["id"], {str(feature): 1}).status_code == 422             # 開始前アンケートが無いのに、答えが来たら断る


@pytest.mark.parametrize("changes, word", [({"fatigue": 6}, "疲労"), ({"fatigue": None}, "疲労"), ({"sleep": 25}, "睡眠"), ({"sleep": "abc"}, "睡眠")])
def test_開始前の答えがおかしいと_項目名つきで断り_作業は始まらない(client, setup, changes, word):
    form_id, ids = setup
    response = _start(client, form_id, _before(ids, **changes))
    assert response.status_code == 422 and word in response.json()["detail"] and "開始前" in response.json()["detail"]
    assert client.get("/api/sessions/active").json() is None


def test_開始前アンケートに全項目答えないとスタートできない(client, setup):
    form_id, ids = setup
    assert _start(client, form_id, {str(ids["fatigue"]): 3}).status_code == 422
    assert _start(client, form_id).status_code == 422


@pytest.mark.parametrize("changes, word", [({"fatigue": 0}, "疲労"), ({"fatigue": 2.5}, "疲労"), ({"kind": "その他"}, "作業"), ({"kind": ""}, "作業")])
def test_終了後の答えがおかしいと_項目名つきで断り_入力待ちのまま(client, setup, changes, word):
    form_id, ids = setup
    session = _start(client, form_id, _before(ids)).json()
    client.post(f"/api/sessions/{session['id']}/end")
    response = client.post(f"/api/sessions/{session['id']}/answers", json=_after(ids, **changes))
    assert response.status_code == 422 and word in response.json()["detail"] and "終了後" in response.json()["detail"]
    assert client.get("/api/sessions/active").json()["status"] == "answering"


def test_自由記述は空でもよく_終了後アンケートにない項目は断る(client, setup):
    form_id, ids = setup
    session = _start(client, form_id, _before(ids)).json()
    client.post(f"/api/sessions/{session['id']}/end")
    assert client.post(f"/api/sessions/{session['id']}/answers", json={"values": {**_after(ids)["values"], str(ids["sleep"]): 7}}).status_code == 422   # 睡眠は開始前だけ
    body = _after(ids)
    del body["values"][str(ids["memo"])]
    assert client.post(f"/api/sessions/{session['id']}/answers", json=body).json()["values"][-1]["value"] == ""


def test_作業は同時に1つだけ_終えればまたスタートできる(client, setup):
    form_id, ids = setup
    first = _start(client, form_id, _before(ids)).json()
    assert _start(client, form_id, _before(ids)).status_code == 409
    client.post(f"/api/sessions/{first['id']}/cancel")
    assert _start(client, form_id, _before(ids)).status_code == 201


def test_計測を動かしていないPCでは_準備の段階はnoneで_やり直しは断る(client, setup):
    form_id, ids = setup
    session = _start(client, form_id, _before(ids)).json()
    assert client.get(f"/api/sessions/{session['id']}/calibration").json()["phase"] == "none"
    assert client.post(f"/api/sessions/{session['id']}/recalibrate").status_code == 409


def test_順番を守る_計測中は答えられず_終えた作業は終えられない(client, setup):
    form_id, ids = setup
    session = _start(client, form_id, _before(ids)).json()
    assert client.post(f"/api/sessions/{session['id']}/answers", json=_after(ids)).status_code == 409
    assert client.post(f"/api/sessions/{session['id']}/end").status_code == 200
    assert client.post(f"/api/sessions/{session['id']}/end").status_code == 409
    client.post(f"/api/sessions/{session['id']}/answers", json=_after(ids))
    assert client.post(f"/api/sessions/{session['id']}/answers", json=_after(ids)).status_code == 409
    assert client.post(f"/api/sessions/{session['id']}/cancel").status_code == 409
    assert client.post("/api/sessions/999/end").status_code == 404


def test_中止した作業は記録に残らない(client, setup, tmp_path):
    form_id, ids = setup
    session = _start(client, form_id, _before(ids)).json()
    assert client.post(f"/api/sessions/{session['id']}/cancel").json()["status"] == "cancelled"
    assert client.get("/api/sessions/active").json() is None and client.get(f"/api/forms/{form_id}/answers").json() == []
    assert not (tmp_path / "ml-data" / "all-in" / "sessions.json").exists()


def test_スタート後に特徴量を編集しても_その作業の項目と名前は変わらない(client, setup):
    form_id, ids = setup
    session = _start(client, form_id, _before(ids)).json()
    client.put(f"/api/features/{ids['fatigue']}", json={"name": "名前を変えた", "kind": "text"})
    assert client.get("/api/sessions/active").json()["after_features"][0]["name"] == "疲労"
    client.post(f"/api/sessions/{session['id']}/end")
    record = client.post(f"/api/sessions/{session['id']}/answers", json=_after(ids)).json()
    assert record["values"][2]["name"] == "疲労(終了後)" and record["values"][2]["kind"] == "scale"


def test_作業中のフォームは消せない_消せば記録も消える(client, setup):
    form_id, ids = setup
    session = _start(client, form_id, _before(ids)).json()
    assert client.delete(f"/api/forms/{form_id}").status_code == 409
    client.post(f"/api/sessions/{session['id']}/end")
    client.post(f"/api/sessions/{session['id']}/answers", json=_after(ids))
    assert client.delete(f"/api/forms/{form_id}").status_code == 200 and client.get("/api/sessions/active").json() is None


def test_スタートできるのは_登録済みで参加中の利用者だけ(client, setup):
    form_id, ids = setup
    response = client.post("/api/sessions", json={"form_id": form_id, "user_id": "nobody", "before_values": _before(ids)})
    assert response.status_code == 404 and "登録されていません" in response.json()["detail"]
    make_user(client, "left", "抜けた人", active=False)
    response = client.post("/api/sessions", json={"form_id": form_id, "user_id": "left", "before_values": _before(ids)})
    assert response.status_code == 422 and "参加を終えて" in response.json()["detail"]
    assert client.get("/api/sessions/active").json() is None
    client.put("/api/users/left", json={"active": True})
    assert client.post("/api/sessions", json={"form_id": form_id, "user_id": "LEFT", "before_values": _before(ids)}).json()["user_id"] == "left"   # 大文字でも、同じ人


def test_記録に利用者が残り_sessions_jsonにも書かれる(client, setup, tmp_path):
    form_id, ids = setup
    session = _start(client, form_id, _before(ids), user_id="hayashi").json()
    client.post(f"/api/sessions/{session['id']}/end")
    record = client.post(f"/api/sessions/{session['id']}/answers", json=_after(ids)).json()
    assert record["user_id"] == "hayashi" and record["user_display_name"] == "テスト"
    exported = json.loads((tmp_path / "ml-data" / "all-in" / "sessions.json").read_text(encoding="utf-8"))
    assert exported["sessions"][0]["user_id"] == "hayashi"


def test_記録の件数の指定と_無いフォーム(client, setup):
    form_id, ids = setup
    for _ in range(3):
        session = _start(client, form_id, _before(ids)).json()
        client.post(f"/api/sessions/{session['id']}/end")
        client.post(f"/api/sessions/{session['id']}/answers", json=_after(ids))
    assert len(client.get(f"/api/forms/{form_id}/answers?limit=2").json()) == 2
    assert client.get("/api/forms/999/answers").status_code == 404


def test_data_hubの_collectが動いていたら_スタートを断る(client, setup, tmp_path, monkeypatch):
    form_id, ids = setup
    monkeypatch.setenv("COLLECT_AUTOSTART", "1")
    monkeypatch.setenv("COLLECT_COMMAND", "/nonexistent/program")
    (tmp_path / "collect").mkdir()
    (tmp_path / "collect" / ".collect_state.json").write_text(json.dumps({"pid": os.getpid()}), encoding="utf-8")      # 生きているプロセス番号
    response = _start(client, form_id, _before(ids))
    assert response.status_code == 409 and "data-hub" in response.json()["detail"]
    (tmp_path / "collect" / ".collect_state.json").write_text(json.dumps({"pid": 2 ** 22 + 1}), encoding="utf-8")       # 存在しない番号 = 動いていない
    assert _start(client, form_id, _before(ids)).status_code == 201

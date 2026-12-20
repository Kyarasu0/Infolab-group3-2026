"""環境の閾値: 閾値決めの寿司打(専用の記録)→ collect.py tune で閾値を探す → 環境で使う"""
import json
import sys

from functions import backend_settings, collector, database, environment_service
from tests.conftest import make_form


def _env(client, name="研究室の机") -> dict:
    return client.post("/api/environments", json={"name": name, "sensor": "adxl355"}).json()


def _play(client, environment_id, correct=400, miss=20) -> dict:
    """閾値決めの寿司打を1ゲーム: スタート → 作業終わり → 寿司打の打鍵数を答える"""
    session = client.post(f"/api/environments/{environment_id}/tuning-sessions")
    assert session.status_code == 201, session.text
    session = session.json()
    assert session["tuning"] is True and session["user_id"] == f"env-{environment_id}" and session["before_features"] == []
    assert [f["name"] for f in session["after_features"]] == ["正しく打ったキーの数", "ミスタイプ数"]
    assert client.post(f"/api/sessions/{session['id']}/end").json()["status"] == "answering"
    ids = [str(f["id"]) for f in session["after_features"]]
    answer = client.post(f"/api/sessions/{session['id']}/answers", json={"values": {ids[0]: correct, ids[1]: miss}})
    assert answer.status_code in (200, 201), answer.text
    return session


def _fake_tune(tmp_path, monkeypatch, threshold_mg=4.6):
    """collect.py tune の代わりに、届いた依頼を残して、決まった結果を返す"""
    script = tmp_path / "fake_tune.py"
    script.write_text(
        "import json, sys\n"
        "req = json.load(open(sys.argv[sys.argv.index('--input') + 1]))\n"
        "json.dump(req, open(sys.argv[0] + '.request.json', 'w'))\n"
        "games = [{'id': g['id'], 'answer': g['answer'], 'counted': g['answer'], 'ratio': 1.0} for g in req['games']]\n"
        f"ref = {{'threshold_g': {threshold_mg / 1000}, 'noise_threshold_g': 0.003, 'noise_mg': 1.0, 'floor_ref_g': 0.0014, 'effective_rate_hz': 997.0,"
        " 'gravity': [0, 0, 1], 'gravity_g': 1.0, 'amp_max_g': 0.07, 'centroid_lo_hz': 34.0, 'centroid_hi_hz': 95.0, 'peak_median_g': 0.015,"
        " 'detect_version': '0.4', 'tuned': True, 'based_on': len(games)}\n"
        f"print(json.dumps({{'ok': True, 'threshold_mg': {threshold_mg}, 'within': True, 'tolerance': 0.1, 'games': games, 'missing': [], 'reference': ref}}))\n",
        encoding="utf-8")
    monkeypatch.setenv("COLLECT_COMMAND", f"{sys.executable} {script}")
    return script


def test_閾値決めの寿司打は_研究用のフォームの一覧に出ず_記録が環境に残る(client):
    env = _env(client)
    make_form(client, name="寿司打", data_folder="sushida-version1")
    _play(client, env["id"], correct=391, miss=25)
    _play(client, env["id"], correct=471, miss=10)
    assert [form["name"] for form in client.get("/api/forms").json()] == ["寿司打"]          # 内部のフォームは、出さない
    state = client.get(f"/api/environments/{env['id']}/tuning").json()
    assert [game["answer"] for game in state["games"]] == [481, 416]                     # 新しい順。正しく打ったキーの数 + ミスタイプ数
    assert state["applied"] is None and state["latest"] is None
    assert (backend_settings.ML_DATA_DIR / "_tuning" / "sessions.json").exists()          # 研究用とは別のフォルダ


def test_閾値を探して使うと_その環境の計測に_閾値決めの基準が渡る(client, tmp_path, monkeypatch):
    env = _env(client)
    for _ in range(6):
        _play(client, env["id"])
    script = _fake_tune(tmp_path, monkeypatch)
    found = client.post(f"/api/environments/{env['id']}/tuning/search")
    assert found.status_code == 200, found.text
    found = found.json()
    request = json.loads((tmp_path / "fake_tune.py.request.json").read_text())
    assert len(request["games"]) == 5 and request["name"] == f"env-{env['id']}" and request["data_dir"].endswith("_tuning")     # 直近5回
    assert found["threshold_mg"] == 4.6 and found["applied"] is False
    assert client.get("/api/environments").json()[0]["threshold"] is None                 # 使うと決めるまでは、環境の閾値は空
    with database.connect() as conn:
        assert environment_service.get_reference(conn, env["id"]) is None                 # 使うと決めるまでは、渡さない
    applied = client.post(f"/api/environments/{env['id']}/thresholds/{found['id']}/apply").json()
    assert applied["threshold"]["threshold_mg"] == 4.6 and applied["threshold"]["applied"] is True
    args = collector._reference_args(env["id"], use_reference=False)                     # 準備のやり直しでも、閾値決めの基準を使う
    assert args[0] == "--reference"
    assert json.loads(open(args[1]).read())["tuned"] is True
    assert script.exists()


def test_閾値決めの記録が無いと_探せない(client):
    env = _env(client)
    response = client.post(f"/api/environments/{env['id']}/tuning/search")
    assert response.status_code == 422 and "閾値決めの寿司打" in response.json()["detail"]


def test_保存先_tuning_は_研究用のフォームに使えない(client):
    response = client.post("/api/forms", json={"name": "x", "data_folder": "_tuning", "after_feature_ids": []})
    assert response.status_code == 422


def test_準備の画面の合図_閾値決めと_閾値を決めた環境():
    from functions import calibration_status as cs
    cs.mark_preparing(901)
    assert cs.apply_line(901, "  閾値決めの計測です。30秒のタイピングは省きます（このあと寿司打を1ゲームしてください）") == "ok"
    assert "寿司打を1ゲーム" in cs.status(901)["warning"]
    cs.mark_preparing(902)
    cs.apply_line(902, "  ⚠ 閾値を決めたときと違います（傾き 8.0° ずれ（許容 5°））。センサを貼り直した・机を替えたときは、閾値を決め直してください")
    assert cs.apply_line(902, "  環境の閾値を使います（閾値決めの寿司打 5 回から、4.6 mg）。30秒のタイピングは省きます") == "ok"
    warning = cs.status(902)["warning"]
    assert "閾値を決めたときと違いました(傾き 8.0° ずれ（許容 5°）)" in warning and "環境の閾値(4.6 mg)を使いました" in warning


def test_環境の一覧に_閾値決めの寿司打の回数が出る(client):
    env = _env(client)
    assert client.get("/api/environments").json()[0]["tuning_games"] == 0
    _play(client, env["id"]); _play(client, env["id"])
    assert client.get("/api/environments").json()[0]["tuning_games"] == 2

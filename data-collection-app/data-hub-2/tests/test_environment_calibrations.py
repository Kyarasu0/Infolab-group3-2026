"""環境ごとの、計測の準備の結果と基準(直近5回の中央値)"""
from functions import calibration_status, collector, database, environment_service
from tests.conftest import make_user
from tests.test_sessions import _start, setup  # noqa: F401  (setup は、フィクスチャ)


def _calibration(threshold_g=0.16, noise_mg=33.0, amp_max_g=0.8, **extra) -> dict:
    return {"threshold_g": threshold_g, "noise_mg": noise_mg, "floor_ref_g": 0.02, "gravity": [0.49, 0.01, 0.93], "gravity_g": 1.05,
            "effective_rate_hz": 1600.0, "fifo_overflow": 0, "ref_events": 50, "amp_max_g": amp_max_g, "centroid_lo_hz": 140.0,
            "centroid_hi_hz": 250.0, "peak_median_g": 0.3, "noise_threshold_g": 0.15, "detect_version": "0.4", **extra}


def _env(client, name="研究室の机", **extra) -> dict:
    return client.post("/api/environments", json={"name": name, **extra}).json()


def _add(client, environment_id, **changes):
    with database.connect() as conn:
        return environment_service.add_calibration(conn, environment_id, None, _calibration(**changes))


def test_使える準備が5回たまると基準ができ_基準は直近5回の中央値(client):
    env = _env(client)
    assert env["calibration"] == {"usable_count": 0, "required": 5, "ready": False, "reference": None}
    for threshold in (0.15, 0.16, 0.17, 0.18):
        _add(client, env["id"], threshold_g=threshold)
    assert client.get("/api/environments").json()[0]["calibration"]["ready"] is False
    _add(client, env["id"], threshold_g=0.30)                                   # 外れた1回があっても、中央値は 0.17
    calibration = client.get("/api/environments").json()[0]["calibration"]
    assert calibration["usable_count"] == 5 and calibration["ready"] is True
    assert calibration["reference"]["threshold_g"] == 0.17 and calibration["reference"]["based_on"] == 5
    assert calibration["reference"]["gravity"] == [0.49, 0.01, 0.93] and calibration["reference"]["amp_max_g"] == 0.8
    _add(client, env["id"], threshold_g=0.20)                                   # 6回目: 直近5回(0.16 0.17 0.18 0.30 0.20)の中央値 = 0.18
    assert client.get("/api/environments").json()[0]["calibration"]["reference"]["threshold_g"] == 0.18


def test_基準に使えない準備は_数えない_記録には残る(client):
    env = _env(client)                                                          # センサは ADXL345(ノイズの上限 45 mg)
    _add(client, env["id"], amp_max_g=None)                                     # 打鍵が足りず、タイピングの基準が取れなかった
    _add(client, env["id"], noise_mg=47.1)                                      # 静止時ノイズが大きすぎる
    _add(client, env["id"], fifo_overflow=3)                                    # FIFO が溢れた
    _add(client, env["id"])
    records = client.get(f"/api/environments/{env['id']}/calibrations").json()
    assert [r["usable"] for r in records] == [True, False, False, False]        # 新しい順
    assert client.get("/api/environments").json()[0]["calibration"]["usable_count"] == 1


def test_前の版の数え方の準備は_基準に使わない_記録には残る(client):
    env = _env(client)
    for _ in range(5):
        _add(client, env["id"], detect_version=None)                            # 0.3 の準備(detect_version が無い)
    calibration = client.get("/api/environments").json()[0]["calibration"]
    assert calibration["usable_count"] == 0 and calibration["reference"] is None
    records = client.get(f"/api/environments/{env['id']}/calibrations").json()
    assert len(records) == 5 and {r["detect_version"] for r in records} == {"0.3"}
    for _ in range(5):
        _add(client, env["id"])                                                 # 0.4 の準備が5回たまると、基準ができる
    reference = client.get("/api/environments").json()[0]["calibration"]["reference"]
    assert reference["detect_version"] == "0.4" and reference["noise_threshold_g"] == 0.15


def test_基準を使った計測は_準備の結果として残さない(client):
    env = _env(client)
    with database.connect() as conn:
        assert environment_service.add_calibration(conn, env["id"], None, _calibration(from_reference=True)) is None
    assert client.get(f"/api/environments/{env['id']}/calibrations").json() == []


def test_無い環境の準備の記録は404(client):
    assert client.get("/api/environments/999/calibrations").status_code == 404


def test_スタートで環境を選ぶと作業に残る_使っていない環境と無い環境は断る(client, setup):
    form_id, ids = setup
    env = _env(client)
    session = _start(client, form_id, {str(ids["fatigue"]): 2, str(ids["sleep"]): 6.5}, environment_id=env["id"]).json()
    assert session["environment_id"] == env["id"] and session["environment_name"] == "研究室の机"
    client.post(f"/api/sessions/{session['id']}/cancel")
    client.put(f"/api/environments/{env['id']}", json={"active": False})
    assert _start(client, form_id, {str(ids["fatigue"]): 2, str(ids["sleep"]): 6.5}, environment_id=env["id"]).status_code == 422
    assert _start(client, form_id, {str(ids["fatigue"]): 2, str(ids["sleep"]): 6.5}, environment_id=999).status_code == 404
    assert _start(client, form_id, {str(ids["fatigue"]): 2, str(ids["sleep"]): 6.5}).json()["environment_id"] is None      # 選ばなくてもよい


def test_計測を動かすとき_環境のセンサが違えば断る(client, setup, monkeypatch):
    form_id, ids = setup
    monkeypatch.setattr(collector, "enabled", lambda: True)
    monkeypatch.setattr(collector, "start", lambda *args, **kwargs: True)
    env355 = _env(client, "355の机", sensor="adxl355")
    env345 = _env(client, "345の机")
    before = {str(ids["fatigue"]): 2, str(ids["sleep"]): 6.5}
    assert _start(client, form_id, before, environment_id=env355["id"]).status_code == 409           # このラズパイは ADXL345
    assert _start(client, form_id, before, environment_id=env345["id"]).status_code == 201


def test_準備が終わると_見張りが後始末を1回呼ぶ(tmp_path):
    log = tmp_path / "start.log"
    log.write_text("キャリブレーション：5秒間\n続けて、ノイズ除去の基準を決めます\n  ▶ 打ってください\n  ■ 終了。手を止めてください\n  打鍵 51 回から基準を決定：大きさの上限 800 mg\n", encoding="utf-8")
    called = []
    calibration_status._watch(7001, log, 0, None, called.append)
    assert called == ["ok"]
    calibration_status.forget(7001)


def test_基準ができた環境だけ_collectに基準を渡し_準備をやり直すときは渡さない(client, tmp_path):
    env = _env(client)
    assert collector._reference_args(env["id"], True) == []                       # まだ、基準が無い
    for _ in range(5):
        _add(client, env["id"])
    assert collector._reference_args(None, True) == []                            # 環境を選ばない
    assert collector._reference_args(env["id"], False) == []                      # 準備をやり直す(必ず、全部の準備)
    args = collector._reference_args(env["id"], True)
    assert args[0] == "--reference" and args[1].endswith("environment_reference.json")
    import json
    reference = json.loads(open(args[1], encoding="utf-8").read())
    assert reference["threshold_g"] == 0.16 and reference["based_on"] == 5 and reference["gravity"] == [0.49, 0.01, 0.93]

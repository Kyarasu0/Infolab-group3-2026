"""使うセンサ(COLLECT_SENSOR)を、collect-2 の --sensor に渡すこと(ラズパイごとに、起動時に決める)"""
from functions import backend_settings
from tests.conftest import make_feature, make_form, make_user
from tests.test_calibration import _wait_for_phase, fake_collect  # noqa: F401(偽の collect.py を使い回す)


def _start(client, user_id="tester"):
    form = make_form(client, "センサ", before=None, after=[make_feature(client)["id"]], data_folder="sensor")
    make_user(client, user_id)
    return client.post("/api/sessions", json={"form_id": form["id"], "user_id": user_id}).json()


def _start_args() -> str:
    lines = (backend_settings.ML_DATA_DIR.parent / "args.txt").read_text(encoding="utf-8").splitlines()
    return next(line for line in lines if line.startswith("start "))


def test_指定しなければ_adxl345で測る(client, fake_collect, monkeypatch):
    monkeypatch.delenv("COLLECT_SENSOR", raising=False)
    session = _start(client)
    assert session["sensor"] == "adxl345"
    _wait_for_phase(client, session["id"], "ok")
    assert _start_args().endswith("--sensor adxl345")


def test_COLLECT_SENSORでadxl355を指定すると_collectに渡り_画面と動作確認にも出る(client, fake_collect, monkeypatch):
    monkeypatch.setenv("COLLECT_SENSOR", " ADXL355 ")             # 大文字・空白があっても、そろえる
    session = _start(client)
    assert session["sensor"] == "adxl355"
    _wait_for_phase(client, session["id"], "ok")
    assert _start_args().endswith("--sensor adxl355")
    health = client.get("/api/health").json()
    assert {key: health[key] for key in ("status", "collect_enabled", "sensor")} == {"status": "ok", "collect_enabled": True, "sensor": "adxl355"}


def test_間違った値なら_計測を始めずに理由を出す(client, fake_collect, monkeypatch):
    monkeypatch.setenv("COLLECT_SENSOR", "adxl999")
    session = _start(client)
    body = _wait_for_phase(client, session["id"], "error")
    assert "COLLECT_SENSOR" in body["detail"] and "adxl999" in body["detail"]
    args_file = backend_settings.ML_DATA_DIR.parent / "args.txt"
    assert not args_file.exists() or "start " not in args_file.read_text(encoding="utf-8")
    assert client.post(f"/api/sessions/{session['id']}/end").status_code == 200       # 作業そのものは、終えられる


def test_計測しないPCでは_センサはnull(client, monkeypatch):
    monkeypatch.setenv("COLLECT_SENSOR", "adxl355")
    session = _start(client)
    assert session["collect_enabled"] is False and session["sensor"] is None

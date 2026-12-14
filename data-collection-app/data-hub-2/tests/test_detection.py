"""記録の打鍵の検出数(答えの打鍵数と、計測が検出した打鍵数)"""
from datetime import datetime, timedelta

from tests.conftest import make_feature, make_form


def _record(client, after_values):
    """答えまで終えた記録を1件作る(終了後に、単位が「回」の数値を入れる)"""
    ids = {name: make_feature(client, name, "number", min_value=0, max_value=9999, unit=unit)["id"]
           for name, unit in [("正しく打ったキーの数", "回"), ("ミスタイプ数", "回"), ("速さ", "回/秒")]}
    form = make_form(client, "寿司打", before=None, after=list(ids.values()), data_folder="sushida")
    client.post("/api/users", json={"user_id": "tester", "display_name": "テスト"})
    session = client.post("/api/sessions", json={"form_id": form["id"], "user_id": "tester", "before_values": {}}).json()
    client.post(f"/api/sessions/{session['id']}/end")
    values = {str(ids["正しく打ったキーの数"]): after_values[0], str(ids["ミスタイプ数"]): after_values[1], str(ids["速さ"]): 4.5}
    return client.post(f"/api/sessions/{session['id']}/answers", json={"values": values}).json()


def _write_events(tmp_path, record, rows):
    """rows: (開始から何秒後か, kept, removed_by)。作業の時間に入る振動を、events.csv に書く"""
    started = datetime.fromisoformat(record["started_at"]).astimezone()
    folder = tmp_path / "ml-data" / "sushida" / "tester" / started.date().isoformat()
    folder.mkdir(parents=True)
    lines = ["time,window_start,peak_g,centroid_hz,lowband_ratio,segment_id,kept,removed_by"]
    lines += [f"{(started + timedelta(seconds=sec)).isoformat(timespec='milliseconds')},{started.isoformat()},0.02,100,0.5,0,{kept},{reason}" for sec, kept, reason in rows]
    (folder / "events.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_答えの打鍵数は単位が回の数値の合計_計測は残した数と弾いた数と理由を返す(client, tmp_path):
    record = _record(client, (10, 3))
    _write_events(tmp_path, record, [(0, 1, ""), (0, 1, ""), (0, 0, "loud"), (0, 0, "frequency;loud"), (0, 0, "amplitude"), (3600, 1, "")])   # 最後は作業の時間の外
    detection = client.get(f"/api/sessions/{record['id']}/detection").json()
    assert detection["answer"] == {"items": [{"name": "正しく打ったキーの数(終了後)", "value": 10, "unit": "回"}, {"name": "ミスタイプ数(終了後)", "value": 3, "unit": "回"}], "total": 13}
    assert detection["sensor"] == {"available": True, "kept": 2, "removed": 3, "total": 5, "removed_by": {"loud": 2, "frequency": 1, "amplitude": 1}}


def test_計測のデータが無い記録は_計測なしと返す(client):
    record = _record(client, (10, 3))
    assert client.get(f"/api/sessions/{record['id']}/detection").json()["sensor"]["available"] is False


def test_記録でない作業は_見つからない(client):
    assert client.get("/api/sessions/999/detection").status_code == 404

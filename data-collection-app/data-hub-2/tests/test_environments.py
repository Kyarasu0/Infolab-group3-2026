"""計測の環境の登録"""
import pytest


def _make(client, name="研究室の机", **extra) -> dict:
    response = client.post("/api/environments", json={"name": name, **extra})
    assert response.status_code == 201, response.text
    return response.json()


def test_環境を登録し_一覧で読め_直せる(client):
    created = _make(client, "研究室の机", note="MacBook の左手前に貼る")
    assert (created["name"], created["sensor"], created["note"], created["active"]) == ("研究室の机", "adxl345", "MacBook の左手前に貼る", True)
    _make(client, "自宅の机", sensor="ADXL355")
    assert [(e["name"], e["sensor"]) for e in client.get("/api/environments").json()] == [("研究室の机", "adxl345"), ("自宅の机", "adxl355")]
    edited = client.put(f"/api/environments/{created['id']}", json={"note": "貼り直した", "active": False}).json()
    assert (edited["name"], edited["note"], edited["active"]) == ("研究室の机", "貼り直した", False)      # 送らなかった項目は、そのまま


def test_名前は重ならず_空や長すぎる名前_知らないセンサは断る(client):
    first = _make(client, "研究室の机")
    assert client.post("/api/environments", json={"name": " 研究室の机 "}).status_code == 409
    assert client.post("/api/environments", json={"name": "  "}).status_code == 422
    assert client.post("/api/environments", json={"name": "あ" * 41}).status_code == 422
    assert client.post("/api/environments", json={"name": "新しい", "sensor": "adxl999"}).status_code == 422
    other = _make(client, "自宅の机")
    assert client.put(f"/api/environments/{other['id']}", json={"name": "研究室の机"}).status_code == 409
    assert client.put(f"/api/environments/{first['id']}", json={"name": "研究室の机"}).status_code == 200       # 自分の名前のままなら、よい


def test_無い環境は404(client):
    assert client.put("/api/environments/999", json={"note": "x"}).status_code == 404


@pytest.mark.parametrize("field,value", [("note", "あ" * 1001)])
def test_長すぎるメモは断る(client, field, value):
    assert client.post("/api/environments", json={"name": "a", field: value}).status_code == 422

"""利用者の登録(data-hub の利用者の登録と同じ考え方)"""
import pytest

from tests.conftest import make_user


def test_利用者を登録し_一覧で読め_表示名を直せる(client):
    created = make_user(client, "hayashi", "林")
    assert created["user_id"] == "hayashi" and created["display_name"] == "林" and created["active"] is True and created["record_count"] == 0
    make_user(client, "kawano", "川野")
    assert [user["user_id"] for user in client.get("/api/users").json()] == ["hayashi", "kawano"]
    edited = client.put("/api/users/hayashi", json={"display_name": "林さん", "note": "メモ"}).json()
    assert (edited["display_name"], edited["note"], edited["active"]) == ("林さん", "メモ", True)


def test_利用者IDは小文字にそろえ_表示名は省略できる(client):
    created = client.post("/api/users", json={"user_id": "  Hayashi_1 "}).json()
    assert created["user_id"] == "hayashi_1" and created["display_name"] == ""
    assert client.put("/api/users/HAYASHI_1", json={"note": "x"}).status_code == 200                # 大文字で呼んでも、同じ人


@pytest.mark.parametrize("user_id", ["", "日本語", "a b", "a/b", "x" * 33, "../x"])
def test_おかしな利用者IDは断る(client, user_id):
    response = client.post("/api/users", json={"user_id": user_id})
    assert response.status_code == 422 and isinstance(response.json()["detail"], str)


def test_同じ利用者IDは登録できない_長すぎる表示名も断る(client):
    make_user(client, "hayashi")
    assert client.post("/api/users", json={"user_id": "HAYASHI"}).status_code == 409
    assert client.post("/api/users", json={"user_id": "new", "display_name": "あ" * 65}).status_code == 422
    assert client.put("/api/users/hayashi", json={"display_name": "あ" * 65}).status_code == 422


def test_直すのは送った項目だけ_参加を終えた人はactiveで表す(client):
    make_user(client, "hayashi", "林", note="元のメモ")
    left = client.put("/api/users/hayashi", json={"active": False}).json()
    assert left["active"] is False and left["display_name"] == "林" and left["note"] == "元のメモ"          # 送らなかった項目は、そのまま
    assert client.put("/api/users/hayashi", json={"active": True}).json()["active"] is True


def test_無い利用者は404(client):
    assert client.put("/api/users/nobody", json={"note": "x"}).status_code == 404

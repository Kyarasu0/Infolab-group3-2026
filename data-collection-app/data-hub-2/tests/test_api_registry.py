"""api-list.json と、api/ のファイルの対応"""
from functions.api_list_loader import feature_kind_names, load_api_list
from functions.api_registry import API_DIR, find_unlisted_api_files, load_api_handler


def test_全APIの担当ファイルがあり_名前と同じ関数がある():
    for api in load_api_list():
        assert (API_DIR / api["handler_file"]).exists()
        assert api["handler_file"] == api["name"].replace("_", "-") + ".py"
        assert callable(load_api_handler(api))


def test_api_dirのファイルは全て一覧に載り_重複も説明の書き忘れもない():
    apis = load_api_list()
    assert find_unlisted_api_files(apis) == set()
    assert len({api["name"] for api in apis}) == len(apis) and len({(api["method"], api["path"]) for api in apis}) == len(apis)
    assert all(api["description"].strip() for api in apis)


def test_特徴量の種類は_フロントと共有のJSONから読む():
    assert feature_kind_names() == ["scale", "number", "choice", "text"]


def test_動作確認(client):
    # 計測を動かすか・使うセンサも返す(林: COLLECT_SENSOR を足したため。テストでは計測を動かさない)
    health = client.get("/api/health").json()
    assert {key: health[key] for key in ("status", "collect_enabled", "sensor")} == {"status": "ok", "collect_enabled": False, "sensor": "adxl345"}

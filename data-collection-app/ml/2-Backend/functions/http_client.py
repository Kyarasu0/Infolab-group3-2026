"""別のサーバーへ JSON を POST する(標準ライブラリだけ)"""
import json
import urllib.request


def post_json(url: str, payload: dict, timeout_sec: float) -> dict:
    """JSON を送り、返ってきた JSON を返す。失敗(接続できない・エラー応答・時間切れ)は、例外(OSError の仲間)になる"""
    request = urllib.request.Request(
        url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(request, timeout=timeout_sec) as response:
        body = response.read().decode("utf-8")
    return json.loads(body) if body else {}

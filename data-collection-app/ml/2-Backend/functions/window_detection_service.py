"""個人用ML: data-hub から届いた窓で、検知して、異常なら通知する

  1. 打鍵の少ない窓は、判定しない(normal 扱い。学習の選定と同じ min_events)
  2. 検知用のシナリオで、状態を判定する
  3. 異常(fatigue / stress / both)なら、全体用ML(ML_GLOBAL_URL)に、状態と特徴量を送って、サブタイプ(クラスタ番号)をもらう
     (全体用に届かないときは、サブタイプなしで進める。通知を止めない)
  4. notify_url があれば、通知する(通知の失敗は、結果に書くだけで、エラーにしない)
"""
from typing import Optional

from functions import prediction_service, process_loader
from functions.backend_settings import GLOBAL_URL
from functions.http_client import post_json

ABNORMAL_STATES = ("fatigue", "stress", "both")
GLOBAL_TIMEOUT_SEC = 8
NOTIFY_TIMEOUT_SEC = 8


def detect(user_id: str, session_id: Optional[int], windows: list, notify_url: Optional[str], scenario: str = None) -> dict:
    settings = process_loader.load_process("01_selection_layer").load_settings()
    keys, min_events = settings["feature_keys"], settings.get("min_events", 0)

    # 1. 窓から特徴量の列を取り出す(無い列は null)。打鍵の少ない窓は、判定しない
    rows = [[window.get(key) for key in keys] for window in windows]
    judged = [i for i, window in enumerate(windows) if (window.get("n_events") or 0) >= min_events]
    results = [{"window_end": window.get("window_end"), "state": "normal", "subtype": None, "anomaly_score": None,
                "state_probabilities": None, "skipped": "打鍵が少ない窓です"} for window in windows]
    if not judged:
        return {"results": results}

    # 2. 判定する(欠損は、学習時の中央値で埋める)
    prediction = prediction_service.predict([rows[i] for i in judged], scenario)
    runner = prediction_service.get_runner(prediction["scenario"])
    filled = runner.prepare_input([rows[i] for i in judged])
    for i, result, features in zip(judged, prediction["results"], filled):
        results[i] = {"window_end": windows[i].get("window_end"), **result, "_features": features.tolist()}

    # 3. 異常な窓は、全体用のサブタイプをもらい、通知する
    for result in results:
        features = result.pop("_features", None)
        if result["state"] not in ABNORMAL_STATES:
            continue
        subtype = _global_subtype(result["state"], features, keys)
        if subtype is not None:
            result["subtype"] = subtype
        if notify_url:
            result["notified"] = _notify(notify_url, user_id, session_id, result)
    return {"results": results}


def _global_subtype(state: str, features: list, keys: list) -> Optional[int]:
    if not GLOBAL_URL:
        return None
    try:
        answer = post_json(GLOBAL_URL + "/api/subtype", {"state": state, "samples": [features], "feature_keys": keys}, GLOBAL_TIMEOUT_SEC)
        return int(answer["subtypes"][0])
    except (OSError, ValueError, KeyError, IndexError):
        return None


def _notify(notify_url: str, user_id: str, session_id: Optional[int], result: dict) -> dict:
    probabilities = result.get("state_probabilities") or {}
    both = probabilities.get("both", 0.0)
    payload = {"user_id": user_id, "state": result["state"], "window_end": result["window_end"], "subtype": result["subtype"]}
    if session_id is not None:
        payload["session_id"] = session_id
    if probabilities:
        payload["fatigue"] = round(min(1.0, probabilities.get("fatigue", 0.0) + both), 4)
        payload["stress"] = round(min(1.0, probabilities.get("stress", 0.0) + both), 4)
    try:
        return post_json(notify_url, payload, NOTIFY_TIMEOUT_SEC)
    except (OSError, ValueError) as error:
        return {"delivered": False, "reason": f"通知に失敗しました: {error}"}

"""「判定だけ」のシナリオ(AE だけ・LSTM だけ)で、通常か異常かを判定できるかを調べる

状態(疲労・ストレス)を当てる SVM などは使わない。通常のデータだけで AE / LSTM を学習し、再構成誤差が閾値以上なら「異常」と判定する。
シナリオは scenarios/detection/ に置く(scenarios/ 直下の、状態を当てるシナリオとは別。画面の一覧・全シナリオの比較には出ない)。

評価は、作業のまとまり(sitting)ごとに分ける「まとまり抜き」:
  1つのまとまりを評価用に取り分け、残りのまとまりの「通常」だけで学習して、取り分けたまとまりの全部(通常も異常も)を判定する。
  学習に入る前の、別の時間帯のデータで判定できるかを見る(同じ時間帯のデータが、学習と評価の両方に入らない)。
単位(unit):
  AE   : 1サンプル(寿司打の1記録の特徴量)
  LSTM : 同じまとまりの中の、続いた sequence_length 個のサンプルの並び(1つずつずらす)。並びの中に異常が1つでもあれば、異常の並び
"""
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from sklearn.metrics import roc_auc_score

from models.autoencoder.autoencoder import Autoencoder
from models.common import load_json
from models.lstm_autoencoder.lstm_autoencoder import LstmAutoencoder
from scenarios.scenario_markdown_parser import parse_scenario_markdown

DETECTION_DIR = Path(__file__).parent / "detection"
MODELS_DIR = Path(__file__).resolve().parent.parent / "models"
DEFAULT_PARAMS = {"autoencoder": MODELS_DIR / "autoencoder" / "autoencoder.json",
                  "lstm_autoencoder": MODELS_DIR / "lstm_autoencoder" / "lstm_autoencoder.json"}
MIN_TRAIN_UNITS = 5          # 学習に使う通常の単位が、これより少ない分割は、評価しない


def list_detection_names() -> list:
    return sorted(path.stem for path in DETECTION_DIR.glob("*.md") if path.stem.lower() != "readme")


def load_detection_scenario(name: str) -> dict:
    """md を読んで、検査する(パイプラインは、AE か LSTM のどちらか1つだけ)"""
    scenario = parse_scenario_markdown((DETECTION_DIR / f"{name}.md").read_text(encoding="utf-8"))
    scenario["name"] = name
    models = [stage["model"] for stage in scenario["pipeline"]]
    if len(models) != 1 or models[0] not in DEFAULT_PARAMS:
        raise ValueError(f"判定だけのシナリオは、autoencoder か lstm_autoencoder を1つだけ書いてください(書かれたモデル: {', '.join(models)})")
    data = scenario.get("data") or {}
    if not data.get("features"):
        raise ValueError("「## データ」に、「- 特徴量: ...」を書いてください")
    scenario["model"] = models[0]
    scenario["parameters"] = {**load_json(DEFAULT_PARAMS[models[0]]), **scenario.get("parameters", {}).get(models[0], {})}
    scenario["sequence_length"] = data.get("sequence_length", 3) if models[0] == "lstm_autoencoder" else 1
    return scenario


@dataclass
class Unit:
    session_ids: list
    sitting: int
    abnormal: bool
    x: np.ndarray            # AE: (特徴量数,)  LSTM: (系列の長さ, 特徴量数)


def build_units(samples: list, model: str, length: int) -> list:
    """サンプルの並びから、判定の単位を作る(LSTM は、同じまとまりの中で、続いた length 個ずつ。1つずつずらす)"""
    if model == "autoencoder":
        return [Unit([s.session_id], s.sitting, s.abnormal, np.array(s.x, dtype=float)) for s in samples]
    units = []
    for sitting in sorted({s.sitting for s in samples}):
        group = sorted((s for s in samples if s.sitting == sitting), key=lambda s: s.started)
        for start in range(len(group) - length + 1):
            part = group[start:start + length]
            units.append(Unit([s.session_id for s in part], sitting, any(s.abnormal for s in part), np.array([s.x for s in part], dtype=float)))
    return units


def _fit_and_score(scenario: dict, train: list, test: list, on_epoch=None) -> tuple:
    """通常の単位だけで学習し、評価の単位の誤差と、閾値を返す"""
    if scenario["model"] == "autoencoder":
        model = Autoencoder(scenario["parameters"])
        model.fit(np.array([u.x for u in train]), on_epoch)
        return model.reconstruction_error(np.array([u.x for u in test])), model.anomaly_threshold, model.loss_history
    model = LstmAutoencoder(scenario["parameters"])
    model.fit([u.x for u in train], on_epoch)
    return model.reconstruction_error([u.x for u in test]), model.anomaly_threshold, model.loss_history


def evaluate(sample_set, scenario: dict, on_epoch=None) -> dict:
    """まとまり抜きで評価して、単位ごとの判定と、全体の指標を返す"""
    units = build_units(sample_set.samples, scenario["model"], scenario["sequence_length"])
    folds, results = [], []
    for sitting in sorted({u.sitting for u in units}):
        train = [u for u in units if u.sitting != sitting and not u.abnormal]
        test = [u for u in units if u.sitting == sitting]
        if len(train) < MIN_TRAIN_UNITS:
            folds.append({"sitting": sitting, "status": "skipped", "reason": f"学習に使える通常の単位が{len(train)}個しかありません(最低{MIN_TRAIN_UNITS}個)", "test_units": len(test)})
            continue
        errors, threshold, loss_history = _fit_and_score(scenario, train, test, on_epoch)
        folds.append({"sitting": sitting, "status": "evaluated", "train_units": len(train), "test_units": len(test),
                      "threshold": float(threshold), "final_loss": float(loss_history[-1]) if loss_history else None})
        for unit, error in zip(test, errors):
            ratio = float(error / threshold) if threshold > 0 else float("inf")      # 閾値の何倍か(1以上なら、異常と判定)
            results.append({"session_ids": unit.session_ids, "sitting": sitting, "abnormal": unit.abnormal,
                            "error": float(error), "ratio": ratio, "flagged": bool(error >= threshold)})
    return {"scenario": scenario["name"], "model": scenario["model"], "sequence_length": scenario["sequence_length"],
            "units": results, "folds": folds, "metrics": _metrics(results)}


LEAVE_ONE_OUT = "leave-one-out"      # 「## 評価」の「計画」に書くと、通常を1件ずつ外す評価になる(AE だけ。仕分けたフォルダのサンプルで使う)


def evaluate_leave_one_out(sample_set, scenario: dict, on_epoch=None) -> dict:
    """通常を1件ずつ外す評価(AE)

    通常の1件を評価用に取り分け、残りの通常だけで学習する。取り分けた通常(通常の判定)と、異常の全部(異常の判定)の誤差を測る。
    通常の件数ぶん繰り返す。異常は、学習に入らないので、繰り返すたびに測り、閾値の何倍か(ratio)の平均を、その異常の値にする。
    異常と判定するのは、通常は、その回の ratio が1以上のとき。異常は、平均の ratio が1以上のとき。
    """
    units = build_units(sample_set.samples, scenario["model"], 1)
    normal, abnormal = [u for u in units if not u.abnormal], [u for u in units if u.abnormal]
    folds, normal_results, abnormal_ratios = [], [], {id(u): [] for u in abnormal}
    for index, held_out in enumerate(normal):
        train = normal[:index] + normal[index + 1:]
        if len(train) < MIN_TRAIN_UNITS:
            folds.append({"held_out": held_out.session_ids, "status": "skipped", "reason": f"学習に使える通常が{len(train)}個しかありません(最低{MIN_TRAIN_UNITS}個)"})
            continue
        errors, threshold, loss_history = _fit_and_score(scenario, train, [held_out] + abnormal, on_epoch)
        folds.append({"held_out": held_out.session_ids, "status": "evaluated", "train_units": len(train), "threshold": float(threshold),
                      "final_loss": float(loss_history[-1]) if loss_history else None})
        ratios = [float(e / threshold) if threshold > 0 else float("inf") for e in errors]
        normal_results.append({"session_ids": held_out.session_ids, "sitting": held_out.sitting, "abnormal": False, "error": float(errors[0]),
                               "ratio": ratios[0], "flagged": ratios[0] >= 1})
        for unit, ratio in zip(abnormal, ratios[1:]):
            abnormal_ratios[id(unit)].append(ratio)
    abnormal_results = []
    for unit in abnormal:
        values = abnormal_ratios[id(unit)]
        if values:
            mean = float(np.mean(values))
            abnormal_results.append({"session_ids": unit.session_ids, "sitting": unit.sitting, "abnormal": True, "error": None, "ratio": mean,
                                     "ratio_min": float(min(values)), "ratio_max": float(max(values)), "flagged": mean >= 1})
    results = normal_results + abnormal_results
    return {"scenario": scenario["name"], "model": scenario["model"], "sequence_length": 1, "units": results, "folds": folds, "metrics": _metrics(results)}


def _metrics(results: list) -> dict:
    abnormal = [r for r in results if r["abnormal"]]
    normal = [r for r in results if not r["abnormal"]]
    metrics = {"n_normal": len(normal), "n_abnormal": len(abnormal), "detection_rate": None, "false_alarm_rate": None,
               "balanced_accuracy": None, "roc_auc": None}
    if abnormal:
        metrics["detection_rate"] = float(np.mean([r["flagged"] for r in abnormal]))
    if normal:
        metrics["false_alarm_rate"] = float(np.mean([r["flagged"] for r in normal]))
    if abnormal and normal:
        metrics["balanced_accuracy"] = (metrics["detection_rate"] + 1 - metrics["false_alarm_rate"]) / 2
        ratios = [min(r["ratio"], 1e6) for r in results]
        metrics["roc_auc"] = float(roc_auc_score([int(r["abnormal"]) for r in results], ratios))
    return metrics

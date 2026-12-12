"""01 選定レイヤー: 開始時・休憩時・終了時のスコアから、どの窓を、何の学習に使うかを決める

連続作業 = 答え(開始・休憩・終了)と、次の答えの間。その間の窓を、次の決まりで振り分ける。
「高い」は、疲労かストレスのスコアが high_score(4)以上。

  低 → 低(開始時も終了時も、疲労・ストレスとも低い) : 全部の窓を「通常」にする(AE の学習用)
  低 → 高                                              : 最初の front_normal_ratio(8割)を「通常」、残りを「異常」にする
                                                         異常の名前は、終了時の状態(疲労 / ストレス / 両方)
  高 → 高                                              : 全部の窓を「異常」にする(名前は、終了時の状態)
  高 → 低(回復)                                      : 使わない

通常だけ、または異常だけでも、できる学習は始める(部品ごとに、材料があれば学習する):
  AE           : 通常の窓が、min_windows_to_learn.normal 個以上
  SVM          : 異常が2種類以上(各 abnormal_per_label 個以上)
  クラスタリング: 異常の状態ごとに、abnormal_per_label 個以上
窓が abnormal_per_label 個に満たない状態は、使わない(報告の dropped_labels)。

打鍵が min_events 回に満たない窓(ほとんど打っていない窓)は、疲れの情報を持たないので、使わない(報告の windows.dropped_idle)。

窓の特徴量に、空欄がある(打鍵が少なく、計算できなかった)ときは、空欄が max_missing_features 個までなら、
全部の窓の中央値で埋めて使う。それより多い窓は、使わない(報告の windows.dropped_missing / imputed / feature_medians)。

各窓には、問題データ(feature_keys の特徴量)に、その連続作業の答え(終了時の疲労・ストレス)を足せる
(シナリオの md で、features に fatigue_point・stress_point を書いたとき。予測のときには、答えが無いので、検知では使えない)。
評価では、同じ作業の窓を同じ fold に入れるため、各窓に作業の番号(session_id)を付ける。
"""
import json
import statistics
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

import numpy as np

from functions import data_store
from scenarios.training_data import TrainingData

SETTINGS_PATH = Path(__file__).with_name("process_settings.json")


def load_settings() -> dict:
    return json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))


def apply_scenario(settings: dict, scenario: dict) -> dict:
    """シナリオの「## データ」「## 評価」と features の書き方を、選定の設定に重ねる(高いとみなす点・特徴量の列・答えを入力にするか・評価計画)"""
    from scenarios.scenario_loader import uses_answers
    data = scenario.get("data") or {}
    merged = {**settings, "answers_as_svm_input": uses_answers(scenario)}
    if "dataset" in data:
        merged["dataset"] = data["dataset"]
    if "high_score" in data:
        merged["high_score"] = data["high_score"]
    if data.get("features"):
        merged["feature_keys"] = data["features"]
    if scenario.get("evaluation_plan"):
        merged["evaluation_plan"] = scenario["evaluation_plan"]
    return merged


@dataclass
class Selection:
    data: Optional[TrainingData]   # 学習できる形のデータ(1つも学習できないときは None。片方が無いときは、その配列が空)
    report: dict                   # 何を、どう振り分けたかの報告(report["parts"] に、学習できる部品)
    ready: bool                    # 学習を始められるか(学習できる部品が、1つでもあるか)
    reason: str = ""               # 始められないときの理由


def state_of(answer: dict, high_score: int) -> Optional[str]:
    """答えが「高い」状態か。疲労だけ / ストレスだけ / 両方 / どちらも低い(None)"""
    fatigue, stress = (answer.get("fatigue") or 0) >= high_score, (answer.get("stress") or 0) >= high_score
    return "both" if fatigue and stress else "fatigue" if fatigue else "stress" if stress else None


def _ms(window: dict) -> int:
    return int(datetime.fromisoformat(window["window_start"]).timestamp() * 1000)


def _number(value) -> Optional[float]:
    """数ならそのまま、数の文字列("6.18")なら数にする。空欄・数でない値は None(windows.csv の値は、文字列で届くことがある)"""
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _raw_features(window: dict, keys: list) -> list:
    """窓の特徴量を、keys の順に返す(空欄・数でない値は None)"""
    values = [_number(window.get(key)) for key in keys]
    return [None if v is None or v != v else v for v in values]


def _features(window: dict, keys: list) -> Optional[list]:
    """空欄が1つもない窓の特徴量(1つでも空欄があれば None)"""
    values = _raw_features(window, keys)
    return None if any(v is None for v in values) else values


def _medians(all_values: list, keys: list) -> dict:
    """特徴量ごとの中央値(空欄を埋めるため)。1つも値が無い特徴量は 0"""
    medians = {}
    for column, key in enumerate(keys):
        present = [row[column] for row in all_values if row[column] is not None]
        medians[key] = float(statistics.median(present)) if present else 0.0
    return medians


def _merge_break_answers(answers: list, merge_sec: float) -> list:
    """休憩の答えを、押し直して上書きしたとき(古い答えも残る)は、あとの答えだけにする"""
    kept = []
    for i, answer in enumerate(answers):
        nxt = answers[i + 1] if i + 1 < len(answers) else None
        if (nxt and answer["phase"] == "break" and nxt["phase"] == "break"
                and nxt["answered_at_ms"] - answer["answered_at_ms"] <= merge_sec * 1000):
            continue
        kept.append(answer)
    return kept


def continuous_works(user_id: Optional[str], settings: dict) -> list:
    """連続作業(答えと次の答えの間)を、窓つきで返す。user_id を省くと、全員分"""
    works, windows_of = [], {}
    for session in data_store.list_sessions(user_id):
        answers = _merge_break_answers(data_store.list_answers(session["session_id"]), settings["break_answer_merge_sec"])
        windows = windows_of.setdefault(session["user_id"], sorted(
            ({**w, "_ms": _ms(w)} for w in data_store.list_windows(session["user_id"]) if w.get("window_start")),
            key=lambda w: w["_ms"]))
        for start, end in zip(answers, answers[1:]):
            works.append({"session_id": session["session_id"], "user_id": session["user_id"], "start": start, "end": end,
                          "windows": [w for w in windows if start["answered_at_ms"] <= w["_ms"] < end["answered_at_ms"]]})
    return works


def select(user_id: Optional[str] = None, settings: Optional[dict] = None) -> Selection:
    """データベースの窓と答えから、学習用のデータを作る(settings に dataset があれば、その .db を読む)"""
    settings = settings or load_settings()
    if settings.get("dataset"):
        from functions import dataset_loader
        with dataset_loader.use_dataset(settings["dataset"]):
            return _select(user_id, {**settings, "dataset": None})
    return _select(user_id, settings)


def _select(user_id: Optional[str], settings: dict) -> Selection:
    keys, high, ratio = settings["feature_keys"], settings["high_score"], settings["front_normal_ratio"]
    max_missing = settings.get("max_missing_features", 0)
    min_events = settings.get("min_events", 0)
    use_answers = settings.get("answers_as_svm_input", False)
    report = {"user_id": user_id, "feature_keys": keys, "high_score": high, "answers_as_svm_input": use_answers,
              "continuous_works": {"low_to_low": 0, "low_to_high": 0, "high_to_high": 0, "recovery_excluded": 0, "no_windows": 0},
              "windows": {"normal": 0, "abnormal": {}, "dropped_idle": 0, "dropped_missing": 0, "imputed": 0}}
    normal_rows, labeled_rows, labels, normal_groups, labeled_groups = [], [], [], [], []

    works = continuous_works(user_id, settings)
    # 中央値は、使う窓(打鍵が min_events 回以上)だけから求める
    medians = _medians([_raw_features(w, keys) for work in works for w in work["windows"]
                        if (_number(w.get("n_events")) or 0) >= min_events], keys)
    report["feature_medians"] = medians
    for work in works:
        rows = []
        for window in work["windows"]:
            # 打鍵がほとんどない窓は、使わない
            if (_number(window.get("n_events")) or 0) < min_events:
                report["windows"]["dropped_idle"] += 1
                continue
            raw = _raw_features(window, keys)
            missing = sum(value is None for value in raw)
            if missing > max_missing:
                report["windows"]["dropped_missing"] += 1
                continue
            report["windows"]["imputed"] += 1 if missing else 0
            rows.append([medians[key] if value is None else value for key, value in zip(keys, raw)])
        if not rows:
            report["continuous_works"]["no_windows"] += 1
            continue
        start_state, end_state = state_of(work["start"], high), state_of(work["end"], high)
        answers = [float(work["end"].get("fatigue") or 0), float(work["end"].get("stress") or 0)] if use_answers else []
        rows = [row + answers for row in rows]
        session = work["session_id"]
        if start_state is None and end_state is None:
            report["continuous_works"]["low_to_low"] += 1
            normal, abnormal = rows, []
        elif start_state is None:
            report["continuous_works"]["low_to_high"] += 1
            front = int(len(rows) * ratio)
            normal, abnormal = rows[:front], rows[front:]
        elif end_state is not None:
            report["continuous_works"]["high_to_high"] += 1
            normal, abnormal = [], rows
        else:
            report["continuous_works"]["recovery_excluded"] += 1
            continue
        normal_rows += normal
        normal_groups += [session] * len(normal)
        labeled_rows += abnormal
        labels += [end_state] * len(abnormal)
        labeled_groups += [session] * len(abnormal)

    # 窓が少なすぎる状態は、使わない(SVM の学習・クラスタリングが、成り立たないため)
    need = settings["min_windows_to_learn"]
    dropped = {label: labels.count(label) for label in set(labels) if labels.count(label) < need["abnormal_per_label"]}
    if dropped:
        keep = [i for i, label in enumerate(labels) if label not in dropped]
        labeled_rows, labels, labeled_groups = [labeled_rows[i] for i in keep], [labels[i] for i in keep], [labeled_groups[i] for i in keep]
    report["windows"]["normal"] = len(normal_rows)
    for label in sorted(set(labels)):
        report["windows"]["abnormal"][label] = labels.count(label)

    # 学習できる部品: AE は通常があれば、SVM は異常が2種類あれば、クラスタリングは状態ごとに
    report["parts"] = {"autoencoder": len(normal_rows) >= need["normal"], "svm": len(set(labels)) >= 2,
                       "clustering": sorted(set(labels)), "dropped_labels": dropped}
    parts = report["parts"]
    if not (parts["autoencoder"] or parts["svm"] or parts["clustering"]):
        reason = (f"学習できる材料がありません(通常の窓: {len(normal_rows)} / {need['normal']}、"
                  f"異常: {report['windows']['abnormal']}、少なすぎて使わない状態: {dropped})")
        return Selection(None, report, False, reason)

    width = len(keys) + (2 if use_answers else 0)
    as_array = lambda rows: np.array(rows, dtype=float) if rows else np.empty((0, width))
    data = TrainingData(
        normal_x=as_array(normal_rows), labeled_x=as_array(labeled_rows), labels=np.array(labels, dtype=str),
        feature_dim=len(keys) if use_answers else None,
        normal_groups=np.array(normal_groups, dtype=int), labeled_groups=np.array(labeled_groups, dtype=int))
    return Selection(data, report, True)

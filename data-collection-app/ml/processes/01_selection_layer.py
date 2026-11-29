"""01 選定レイヤー: 開始時・休憩時・終了時のスコアから、どの窓を、何の学習に使うかを決める

連続作業 = 答え(開始・休憩・終了)と、次の答えの間。その間の窓を、次の決まりで振り分ける。
「高い」は、疲労かストレスのスコアが high_score(4)以上。

  低 → 低(開始時も終了時も、疲労・ストレスとも低い) : 全部の窓を「通常」にする(AE の学習用)
  低 → 高                                              : 最初の front_normal_ratio(8割)を「通常」、残りを「異常」にする
                                                         異常の名前は、終了時の状態(疲労 / ストレス / 両方)
  高 → 高                                              : 全部の窓を「異常」にする(名前は、終了時の状態)
  高 → 低(回復)                                      : 使わない

各窓には、問題データ(feature_keys の特徴量)に、その連続作業の答え(終了時の疲労・ストレス)を足せる
(answers_as_svm_input。学習のあいだだけの設定。予測のときには、答えが無いので、使えない)。
評価では、同じ作業の窓を同じ fold に入れるため、各窓に作業の番号(session_id)を付ける。
"""
import json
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


@dataclass
class Selection:
    data: Optional[TrainingData]   # 学習できる形のデータ(足りないときは None)
    report: dict                   # 何を、どう振り分けたかの報告
    ready: bool                    # 学習を始められるか
    reason: str = ""               # 始められないときの理由


def state_of(answer: dict, high_score: int) -> Optional[str]:
    """答えが「高い」状態か。疲労だけ / ストレスだけ / 両方 / どちらも低い(None)"""
    fatigue, stress = (answer.get("fatigue") or 0) >= high_score, (answer.get("stress") or 0) >= high_score
    return "both" if fatigue and stress else "fatigue" if fatigue else "stress" if stress else None


def _ms(window: dict) -> int:
    return int(datetime.fromisoformat(window["window_start"]).timestamp() * 1000)


def _features(window: dict, keys: list) -> Optional[list]:
    values = [window.get(key) for key in keys]
    return None if any(not isinstance(v, (int, float)) or isinstance(v, bool) for v in values) else [float(v) for v in values]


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
    """データベースの窓と答えから、学習用のデータを作る"""
    settings = settings or load_settings()
    keys, high, ratio = settings["feature_keys"], settings["high_score"], settings["front_normal_ratio"]
    use_answers = settings["answers_as_svm_input"]
    report = {"user_id": user_id, "feature_keys": keys, "high_score": high, "answers_as_svm_input": use_answers,
              "continuous_works": {"low_to_low": 0, "low_to_high": 0, "high_to_high": 0, "recovery_excluded": 0, "no_windows": 0},
              "windows": {"normal": 0, "abnormal": {}}}
    normal_rows, labeled_rows, labels, normal_groups, labeled_groups = [], [], [], [], []

    for work in continuous_works(user_id, settings):
        rows = [(w, _features(w, keys)) for w in work["windows"]]
        rows = [features for _, features in rows if features is not None]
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

    report["windows"]["normal"] = len(normal_rows)
    for label in sorted(set(labels)):
        report["windows"]["abnormal"][label] = labels.count(label)

    # 学習を始められるだけの窓があるか(SVM は2種類以上の状態が要る)
    need = settings["min_windows_to_learn"]
    counts = [labels.count(label) for label in set(labels)]
    reason = ""
    if len(normal_rows) < need["normal"]:
        reason = f"通常の窓が足りません({len(normal_rows)} / {need['normal']})"
    elif len(counts) < 2:
        reason = f"異常の状態が2種類以上必要です(今: {len(counts)}種類)"
    elif min(counts) < need["abnormal_per_label"]:
        reason = f"異常の窓が、状態ごとに{need['abnormal_per_label']}個以上必要です(今: {report['windows']['abnormal']})"
    if reason:
        return Selection(None, report, False, reason)

    data = TrainingData(
        normal_x=np.array(normal_rows), labeled_x=np.array(labeled_rows), labels=np.array(labels),
        feature_dim=len(keys) if use_answers else None,
        normal_groups=np.array(normal_groups), labeled_groups=np.array(labeled_groups))
    return Selection(data, report, True)

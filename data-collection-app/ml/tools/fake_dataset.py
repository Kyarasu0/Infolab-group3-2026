"""デモ用: それらしい打鍵の窓・作業・答えを、捏造して、別のDB(data/ml-fake.db)に作る。本物のDB(data/ml.db)は、変えない。

  PYTHONPATH=. .venv/bin/python tools/fake_dataset.py                       # 作るだけ(30作業)
  PYTHONPATH=. .venv/bin/python tools/fake_dataset.py --learn --show-in-ui  # 作って、学習して、学習の画面に出す
  PYTHONPATH=. .venv/bin/python tools/fake_dataset.py --clear-demo          # 画面に出したデモを消す

どんなデータか(すべて架空。実際の人の疲労・ストレスではない):
  ・1人(demo)が、数日にわたって、1日2回ほど作業する。作業は、1〜3つの連続作業(休憩で区切る)でできている
  ・窓は5分ごと。特徴量は、collect.py の windows.csv の列と同じ名前・同じくらいの大きさ
  ・連続作業の終わりの状態は、通常・疲労・ストレス・両方。作業が進むにつれて、少しずつ(後ろほど強く)、特徴量がずれる
      疲労: 打鍵数・速さが減り、速さのばらつきと、中断の頻度が増える。強さは、少し弱くなる
      ストレス: 速さ・強さが増し、強さのばらつきが増える。周波数の重心が、少し上がる
  ・休憩のあとに回復することも、疲れたまま次の連続作業に入ることもある
  ・打鍵が少ない窓の speed_cv などは、ときどき空欄にする(本物の windows.csv と同じ)
"""
import argparse
import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

JST = timezone(timedelta(hours=9))
WINDOW_MS = 300_000
BASE_DAY = datetime(2026, 11, 2, tzinfo=JST)           # 月曜
START_HOURS = (9.0, 16.0)                                # 1日の作業の開始時刻(1日2回。1回の作業は、最長でも約5.5時間で、重ならない)
STATES = ("low", "fatigue", "stress", "both")
# 状態の遷移(行: いまの状態 → 列: 連続作業の終わりの状態)
TRANSITIONS = {
    "low": (0.45, 0.25, 0.22, 0.08),
    "fatigue": (0.40, 0.40, 0.08, 0.12),
    "stress": (0.40, 0.08, 0.40, 0.12),
    "both": (0.40, 0.12, 0.12, 0.36),
}
# 状態ごとの、特徴量のずれ(強さ s = 0〜1 のとき、基準に、(1 + 係数 × s) をかける。重心は、Hz を足す)
EFFECT = {
    "fatigue": {"n_events": -0.35, "speed": -0.25, "speed_cv": 0.35, "strength_median_g": -0.12, "strength_cv": 0.30,
                "strength_top10_g": -0.10, "interrupt_rate_per_min": 0.60, "activity_ratio": -0.35, "centroid_median_hz": -3.0},
    "stress": {"n_events": 0.15, "speed": 0.20, "speed_cv": 0.15, "strength_median_g": 0.20, "strength_cv": 0.35,
               "strength_top10_g": 0.25, "interrupt_rate_per_min": -0.10, "activity_ratio": 0.10, "centroid_median_hz": 4.0},
}
# 基準(通常のとき)の、平均と標準偏差(本物の 1 分の窓の大きさを、5分の窓に直した、それらしい値)
BASELINE = {
    "n_events": (160, 35), "speed": (6.5, 0.9), "speed_cv": (0.55, 0.08), "strength_median_g": (0.21, 0.015),
    "strength_cv": (0.35, 0.06), "strength_top10_g": (0.38, 0.03), "interrupt_rate_per_min": (150, 30),
    "activity_ratio": (0.06, 0.012), "centroid_median_hz": (215, 4),
}


def _scores(state: str, rng) -> tuple:
    """状態に合う、疲労・ストレスのスコア(1〜5)。高い = 4〜5"""
    low = lambda: int(rng.integers(1, 4))
    high = lambda: int(rng.integers(4, 6))
    return {"low": (low(), low()), "fatigue": (high(), low()), "stress": (low(), high()), "both": (high(), high())}[state]


def _window(rng, weights: dict, severity: float) -> dict:
    """窓1つの特徴量。weights は、疲労・ストレスの混ざり方(fatigue, stress)。severity は、0〜1 の強さ"""
    out = {}
    for key, (mean, std) in BASELINE.items():
        value = rng.normal(mean, std)
        for state, weight in weights.items():
            effect = EFFECT[state][key]
            value = value + effect * weight * severity if key == "centroid_median_hz" else value * (1 + effect * weight * severity)
        out[key] = max(value, 0.0)
    out["n_events"] = int(round(out["n_events"]))
    for key in ("speed_cv", "strength_top10_g"):               # 打鍵が少ない窓は、空欄になる
        if rng.random() < 0.03 + 0.10 * (out["n_events"] < 90):
            out[key] = ""
    out.update(coverage=round(float(rng.uniform(0.97, 1.0)), 4), samples=int(rng.integers(235_000, 245_000)))
    return out


def generate(dest: Path, sessions: int = 30, seed: int = 0, user: str = "demo") -> dict:
    """捏造したデータを dest(新しいDB)に作る。件数と、連続作業の種類の数を返す"""
    sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parents[1] / "2-Backend")]
    from functions import data_store                              # テーブルの定義を、本物と同じにする
    dest = Path(dest)
    dest.unlink(missing_ok=True)
    db = sqlite3.connect(dest)
    db.executescript(data_store.SCHEMA)
    rng = np.random.default_rng(seed)
    iso = lambda ms: datetime.fromtimestamp(ms / 1000, tz=JST).isoformat()
    counts = {"windows": 0, "sessions": 0, "answers": 0, "stretches": {}}
    state = "low"

    for index in range(sessions):
        day, slot = divmod(index, len(START_HOURS))
        started = int((BASE_DAY + timedelta(days=day + 2 * (day // 5), hours=START_HOURS[slot])).timestamp() * 1000)
        session_id = index + 1
        answers = [("start", started, *_scores("low", rng))]
        state = "low" if rng.random() < 0.7 else state          # 新しい作業は、たいてい、元気な状態から始める
        clock = started + 60_000                                  # 開始のあと、1分後から、窓が始まる(5分の区切りに、そろえる)
        clock = (clock // WINDOW_MS + 1) * WINDOW_MS
        rows = []
        for stretch in range(int(rng.choice((1, 2, 3), p=(0.6, 0.3, 0.1)))):
            end_state = STATES[int(rng.choice(4, p=TRANSITIONS[state]))]
            n = int(rng.integers(10, 21))
            weights_start = {"fatigue": 0.7, "stress": 0.7} if state == "both" else ({state: 1.0} if state != "low" else {})
            weights_end = {"fatigue": 0.7, "stress": 0.7} if end_state == "both" else ({end_state: 1.0} if end_state != "low" else {})
            for i in range(n):
                ramp = (i / (n - 1)) ** 2                          # 作業が進むほど、強くずれる
                if state == "low" and end_state == "low":
                    weights, severity = {}, 0.0
                elif state == "low":
                    weights, severity = weights_end, ramp
                elif end_state == "low":                           # 回復: 休憩のあと、だんだん戻る
                    weights, severity = weights_start, 0.7 * (1 - ramp)
                else:
                    weights, severity = (weights_end, 0.6 + 0.4 * ramp)
                values = _window(rng, weights, severity)
                rows.append((iso(clock), iso(clock + WINDOW_MS), json.dumps({"window_start": iso(clock), "window_end": iso(clock + WINDOW_MS), **values})))
                clock += WINDOW_MS
            counts["stretches"][f"{state}→{end_state}"] = counts["stretches"].get(f"{state}→{end_state}", 0) + 1
            answers.append(("break", clock + 30_000, *_scores(end_state, rng)))   # 最後は、あとで「終了」に直す
            state = end_state
            clock += 10 * 60_000                                   # 休憩(窓なし)
        _, ended, fatigue, stress = answers[-1]                    # 最後の「休憩」の答えを、「終了」の答えにする
        answers[-1] = ("end", ended, fatigue, stress)
        db.execute("INSERT INTO sessions VALUES (?,?,?,?,?,?,?,?)", (session_id, user, "プログラミング", started, ended, "ended", "button", iso(ended)))
        for phase, at, fatigue, stress in answers:
            db.execute("INSERT INTO answers VALUES (?,?,?,?,?,?)", (session_id, phase, at, fatigue, stress, "{}"))
        for start, end, values_json in rows:
            db.execute("INSERT INTO windows VALUES (?,?,?,?,?)", (user, start, end, values_json, iso(ended)))
        counts["windows"] += len(rows); counts["sessions"] += 1; counts["answers"] += len(answers)
    db.commit(); db.close()
    return counts


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dest", type=Path, default=root / "data" / "ml-fake.db", help="作る捏造データのDB(既定 data/ml-fake.db)")
    parser.add_argument("--sessions", type=int, default=30, help="作業の数(既定 30)")
    parser.add_argument("--seed", type=int, default=0, help="乱数の種(同じ値なら、同じデータ)")
    parser.add_argument("--learn", action="store_true", help="作ったDBで、学習まで動かす")
    parser.add_argument("--show-in-ui", action="store_true", help="--learn の成果物と学習データを、学習の画面が読む場所に置く")
    parser.add_argument("--clear-demo", action="store_true", help="画面に出したデモを消す")
    args = parser.parse_args()
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import demo_runner
    if args.clear_demo:
        print(demo_runner.clear_demo())
        return
    if args.learn:
        demo_runner.set_env(args.dest, args.show_in_ui)          # generate が functions を読み込む前に、設定する
    counts = generate(args.dest, args.sessions, args.seed)
    print(f"捏造データを作りました: {args.dest}\n  {counts}")
    if args.learn:
        demo_runner.print_summary(demo_runner.learn(args.dest, args.show_in_ui))


if __name__ == "__main__":
    main()

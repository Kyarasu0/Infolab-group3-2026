"""試験用: 取り込んだデータ(窓・作業・答え)を、時刻をずらして複製し、別のデータベースに作る。本番のデータ(元のDB)は、変えない。

  data/ml.db(元)を、N倍にして data/ml-test.db に作る(元の1回分 + 時刻を1日ずつずらした複製 N-1回分):
    PYTHONPATH=. .venv/bin/python tools/multiply_windows.py --times 2
  そのまま、試験用のDBで、学習まで動かす(成果物・記録も、試験用の別の場所に置く):
    PYTHONPATH=. .venv/bin/python tools/multiply_windows.py --times 2 --learn
  学習できるだけの数になるまで、自動で増やす。複製の答えを、疲労・ストレス・両方に振り分け、窓を少し揺らして、
  散布図などが見られるデモ用の疑似データにする。画面(学習の画面)に出す:
    PYTHONPATH=. .venv/bin/python tools/multiply_windows.py --times auto --spread-states --learn --show-in-ui
  画面に出したデモを消す:
    PYTHONPATH=. .venv/bin/python tools/multiply_windows.py --clear-demo

複製は、同じ窓・同じ答えの写し(--spread-states では、疑似的に変えたもの)なので、本当の情報は増えない。
学習の動作確認と、画面を見るためだけに使う(成績に意味はない)。
"""
import argparse
import json
import os
import shutil
import sqlite3
import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

DAY_MS = 86_400_000
ID_STEP = 1_000_000          # 複製した作業の番号は、元の番号に、複製の回数 × この数を足す(重ならないように)


def _shift_iso(text, ms: int):
    return text if not text else (datetime.fromisoformat(text) + timedelta(milliseconds=ms)).isoformat()


# --spread-states: 複製(2回目以降)の終了時の答えを、順に、疲労だけ・ストレスだけ・両方 にする
SPREAD_END_ANSWERS = [(5, 1), (1, 5), (4, 4)]
# 窓の特徴量にかける倍率(異常の窓だけ。状態ごとに違う向きにずらして、散布図で分かれて見えるようにする)
SPREAD_SCALE = {(5, 1): 1.6, (1, 5): 0.55, (4, 4): 2.2}


def _perturb(values: dict, rng, jitter: float, scale: float) -> dict:
    """数の特徴量を、少し揺らし(jitter)、倍率(scale)をかける。数でない値(時刻・空欄)は、そのまま"""
    out = dict(values)
    for key, value in values.items():
        if key in ("window_start", "window_end") or value in ("", None):
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        out[key] = number * scale * (1 + rng.normal(0, jitter))
    return out


def multiply(source: Path, dest: Path, times: int, spread_states: bool = False, jitter: float = 0.0, seed: int = 0) -> dict:
    """source のデータを times 倍にして、dest(新しいDB)に作る。{窓, 作業, 答え} の件数を返す

    spread_states: 複製の終了時の答えを、疲労・ストレス・両方に振り分け、最後の2割の窓を、状態ごとにずらす(デモ用の疑似データ)
    jitter       : 複製の窓の特徴量を、この割合(例 0.08 = 8%)だけ、ランダムに揺らす"""
    if times < 1:
        raise ValueError("倍数は、1以上にしてください")
    dest = Path(dest)
    dest.unlink(missing_ok=True)
    src, out = sqlite3.connect(source), sqlite3.connect(dest)
    schema = [row[0] for row in src.execute("SELECT sql FROM sqlite_master WHERE type='table' AND sql IS NOT NULL")]
    for statement in schema:
        out.execute(statement)
    windows = src.execute("SELECT user_id, window_start, window_end, values_json, received_at FROM windows").fetchall()
    sessions = src.execute("SELECT session_id, user_id, task_type, started_at_ms, ended_at_ms, status, end_reason, updated_at FROM sessions").fetchall()
    answers = src.execute("SELECT session_id, phase, answered_at_ms, fatigue, stress, extras_json FROM answers").fetchall()
    for copy in range(times):
        offset, id_offset = copy * DAY_MS, copy * ID_STEP
        rng = np.random.default_rng(seed + copy)
        end_answer = SPREAD_END_ANSWERS[(copy - 1) % len(SPREAD_END_ANSWERS)] if spread_states and copy > 0 else None
        ordered = sorted(windows, key=lambda w: w[1])
        for position, (user, start, end, values_json, received) in enumerate(ordered):
            values = json.loads(values_json)
            values["window_start"], values["window_end"] = _shift_iso(start, offset), _shift_iso(end, offset)
            if copy > 0 and (jitter or end_answer):
                abnormal = end_answer is not None and position >= int(len(ordered) * 0.8)
                values = _perturb(values, rng, jitter, SPREAD_SCALE[end_answer] if abnormal else 1.0)
            out.execute("INSERT INTO windows VALUES (?,?,?,?,?)",
                        (user, values["window_start"], values["window_end"], json.dumps(values, ensure_ascii=False), received))
        for sid, user, task, started, ended, status, reason, updated in sessions:
            out.execute("INSERT INTO sessions VALUES (?,?,?,?,?,?,?,?)",
                        (sid + id_offset, user, task, None if started is None else started + offset,
                         None if ended is None else ended + offset, status, reason, updated))
        for sid, phase, answered, fatigue, stress, extras in answers:
            if end_answer and phase == "end":
                fatigue, stress = end_answer
            elif end_answer and phase == "start":
                fatigue, stress = 1, 1                                 # 開始時は、低くする(低 → 高 の連続作業にするため)
            out.execute("INSERT INTO answers VALUES (?,?,?,?,?,?)", (sid + id_offset, phase, answered + offset, fatigue, stress, extras))
    out.commit()
    counts = {"windows": len(windows) * times, "sessions": len(sessions) * times, "answers": len(answers) * times}
    src.close(); out.close()
    return counts


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", type=Path, default=root / "data" / "ml.db", help="元のDB(既定 data/ml.db)")
    parser.add_argument("--dest", type=Path, default=root / "data" / "ml-test.db", help="作る試験用のDB(既定 data/ml-test.db)")
    parser.add_argument("--times", default="2", help="何倍にするか(既定 2)。auto なら、学習できる数になるまで増やす(--learn が要る)")
    parser.add_argument("--spread-states", action="store_true", help="複製の答えを、疲労・ストレス・両方に振り分ける(デモ用の疑似データ)")
    parser.add_argument("--jitter", type=float, default=None, help="複製の窓を揺らす割合(既定: --spread-states のとき 0.08、それ以外 0)")
    parser.add_argument("--learn", action="store_true", help="作ったDBで、学習まで動かす(成果物・記録は、別の場所に置く)")
    parser.add_argument("--show-in-ui", action="store_true", help="--learn の成果物と学習データを、学習の画面が読む場所に置く(デモを画面で見る。記録は、別の場所のまま)")
    parser.add_argument("--clear-demo", action="store_true", help="--show-in-ui で置いたデモ(成果物・学習データ)を消す")
    args = parser.parse_args()

    if args.clear_demo:
        marker = root / "artifacts" / "DEMO.txt"
        if not marker.exists():
            print("画面に出したデモは、ありません(artifacts/DEMO.txt がありません)")
            return
        shutil.rmtree(root / "artifacts", ignore_errors=True)
        (root / "data" / "training_data.npz").unlink(missing_ok=True)
        print("画面に出したデモを、消しました(artifacts/ と data/training_data.npz)")
        return

    jitter = args.jitter if args.jitter is not None else (0.08 if args.spread_states else 0.0)
    options = dict(spread_states=args.spread_states, jitter=jitter)
    if not args.learn:
        times = int(args.times)
        print(f"作りました: {args.dest}({times}倍) {multiply(args.source, args.dest, times, **options)}")
        return

    # 学習: 本物の記録・DB を上書きしないよう、試験用の場所を指定してから、読み込む
    os.environ.update(ML_DATA_DB=str(args.dest), ML_RECORDS_DIR=str(root / "experiments" / "records-test"))
    if not args.show_in_ui:
        os.environ.update(ML_ARTIFACTS_DIR=str(root / "artifacts-test"), ML_TRAINING_DATA=str(root / "data" / "training_data_test.npz"))
    sys.path[:0] = [str(root), str(root / "2-Backend")]
    from functions import app_state, process_loader                  # 環境変数のあとに読み込む
    app_state.mode_state.change("train")
    selection_layer = process_loader.load_process("01_selection_layer")

    def enough() -> bool:
        """デモで、散布図などが見られる数か: 通常の窓が30個以上、異常は、3種類とも、各6個以上(評価の k=5 分割が成り立つ数)"""
        report = selection_layer.select(None, selection_layer.load_settings()).report
        abnormal = report["windows"]["abnormal"]
        return report["windows"]["normal"] >= 30 and len(abnormal) >= 3 and min(abnormal.values()) >= 6

    if args.times == "auto":
        for times in range(1, 61):
            counts = multiply(args.source, args.dest, times, **options)
            if enough():
                break
        else:
            raise SystemExit("60倍にしても、学習できる数になりません(元のデータが少なすぎます)")
        print(f"学習できる数になるまで増やしました: {times}倍 {counts}")
    else:
        times = int(args.times)
        print(f"作りました: {args.dest}({times}倍) {multiply(args.source, args.dest, times, **options)}")
    run = process_loader.load_process("00_orchestrator").Orchestrator(role="personal").tick(force=True)
    if args.show_in_ui and run and run.get("status") == "learned":
        (root / "artifacts").mkdir(exist_ok=True)
        (root / "artifacts" / "DEMO.txt").write_text("疑似データ(tools/multiply_windows.py)で作った、デモ用の成果物です。消すには --clear-demo\n", encoding="utf-8")
    print(json.dumps(run, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()

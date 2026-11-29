"""試験用: 取り込んだデータ(窓・作業・答え)を、時刻をずらして複製し、別のデータベースに作る。本番のデータ(元のDB)は、変えない。

  data/ml.db(元)を、N倍にして data/ml-test.db に作る(元の1回分 + 時刻を1日ずつずらした複製 N-1回分):
    PYTHONPATH=. .venv/bin/python tools/multiply_windows.py --times 2
  そのまま、試験用のDBで、学習まで動かす(成果物・記録も、試験用の別の場所に置く):
    PYTHONPATH=. .venv/bin/python tools/multiply_windows.py --times 2 --learn

複製は、同じ窓・同じ答えの写しなので、新しい情報は増えない。学習の動作確認のためだけに使う(成績に意味はない)。
"""
import argparse
import json
import os
import sqlite3
import sys
from datetime import datetime, timedelta
from pathlib import Path

DAY_MS = 86_400_000
ID_STEP = 1_000_000          # 複製した作業の番号は、元の番号に、複製の回数 × この数を足す(重ならないように)


def _shift_iso(text, ms: int):
    return text if not text else (datetime.fromisoformat(text) + timedelta(milliseconds=ms)).isoformat()


def multiply(source: Path, dest: Path, times: int) -> dict:
    """source のデータを times 倍にして、dest(新しいDB)に作る。{窓, 作業, 答え} の件数を返す"""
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
        for user, start, end, values_json, received in windows:
            values = json.loads(values_json)
            values["window_start"], values["window_end"] = _shift_iso(start, offset), _shift_iso(end, offset)
            out.execute("INSERT INTO windows VALUES (?,?,?,?,?)",
                        (user, values["window_start"], values["window_end"], json.dumps(values, ensure_ascii=False), received))
        for sid, user, task, started, ended, status, reason, updated in sessions:
            out.execute("INSERT INTO sessions VALUES (?,?,?,?,?,?,?,?)",
                        (sid + id_offset, user, task, None if started is None else started + offset,
                         None if ended is None else ended + offset, status, reason, updated))
        for sid, phase, answered, fatigue, stress, extras in answers:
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
    parser.add_argument("--times", type=int, default=2, help="何倍にするか(既定 2)")
    parser.add_argument("--learn", action="store_true", help="作ったDBで、学習まで動かす(成果物・記録は、別の場所に置く)")
    args = parser.parse_args()
    counts = multiply(args.source, args.dest, args.times)
    print(f"作りました: {args.dest}({args.times}倍) {counts}")
    if not args.learn:
        return

    # 学習: 本物の成果物・記録・学習データを上書きしないよう、試験用の場所を指定してから、読み込む
    os.environ.update(ML_DATA_DB=str(args.dest), ML_ARTIFACTS_DIR=str(root / "artifacts-test"),
                      ML_TRAINING_DATA=str(root / "data" / "training_data_test.npz"), ML_RECORDS_DIR=str(root / "experiments" / "records-test"))
    sys.path[:0] = [str(root), str(root / "2-Backend")]
    from functions import app_state, process_loader                  # 環境変数のあとに読み込む
    app_state.mode_state.change("train")
    run = process_loader.load_process("00_orchestrator").Orchestrator(role="personal").tick(force=True)
    print(json.dumps(run, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()

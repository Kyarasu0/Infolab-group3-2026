"""collect.py が5分ごとに作る窓(windows.csv)を、条件を満たしたものだけ送る(Kyarasu が追加)

送り先は2つ: 林のサーバの DB(collect_windows 表)と、個人用ML。
collect.py 側は変えず、窓のファイル(collect/data/<名前>/<日付>/windows.csv)を、一定間隔で読みに行く。

送らない窓(データが少ない):
  ・samples が少ない(collect.py が特徴量を出せなかった)
  ・coverage が小さい(窓の時間のうち、センサのデータがあった割合が低い)
  ・n_events が少ない(ほとんど打っていない。休憩中など)
しきい値は、環境変数 WINDOW_MIN_COVERAGE(0.8)、WINDOW_MIN_EVENTS(10)で変えられる。
"""

import csv
import json
import os
import threading
from pathlib import Path
from typing import Optional

import ml_forward_by_Kyarasu as ml_forward
import predict_mode  # 追加理由(林): 予測モードのとき、届いた窓を予測にも送るため

COLLECT_DATA_DIR = Path(os.environ.get("COLLECT_DATA_DIR", Path(__file__).resolve().parents[1] / "collect" / "data"))
STATE_FILE = Path(os.environ.get("SENDER_STATE_FILE", Path(__file__).with_name("sender_state_by_Kyarasu.json")))
INTERVAL_SEC = float(os.getenv("SENDER_INTERVAL_SEC", 30))
MIN_SAMPLES = 100                                              # collect.py は、これ未満だと特徴量を空にする
MIN_COVERAGE = float(os.getenv("WINDOW_MIN_COVERAGE", 0.8))
MIN_EVENTS = int(os.getenv("WINDOW_MIN_EVENTS", 10))
_state_lock = threading.Lock()
_threads: dict = {}


def _num(value) -> Optional[float]:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def judge_window_by_Kyarasu(row: dict) -> Optional[str]:
    """送ってよい窓なら None、送らないなら理由を返す"""
    samples, coverage, events = _num(row.get("samples")), _num(row.get("coverage")), _num(row.get("n_events"))
    if samples is None or samples < MIN_SAMPLES:
        return "計測データが少ない(samples)"
    if coverage is None or coverage < MIN_COVERAGE:
        return "計測できた時間が短い(coverage)"
    if events is None or events < MIN_EVENTS:                 # 打鍵が少ないと、speed なども空欄になる。先に、原因のほうを伝える
        return "ほとんど打っていない(休憩など)"
    if _num(row.get("speed")) is None:
        return "特徴量が空"
    return None


def read_windows_by_Kyarasu(user_id: str) -> list:
    """collect.py が保存した、その人の窓を、古い順に全部読む"""
    rows = []
    for day_dir in sorted((COLLECT_DATA_DIR / user_id).glob("*")):
        path = day_dir / "windows.csv"
        if path.is_file():
            with open(path, newline="", encoding="utf-8-sig") as f:
                rows.extend(csv.DictReader(f))
    return rows


def _with_numbers(row: dict) -> dict:
    """windows.csv の値は文字列なので、数の列は数にして、個人用ML に送る(空欄は None、時刻の列は、そのまま)"""
    out = {}
    for key, value in row.items():
        number = _num(value)
        out[key] = value if key in ("window_start", "window_end") else (number if number is not None else (None if value in ("", None) else value))
    return out


def _load_state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _import_to_hub(user_id: str, rows: list) -> None:
    """林のサーバの DB(collect_windows 表)に保存する。同じ窓は2回保存しない"""
    from sqlalchemy.exc import IntegrityError
    from collect_import import _num as parse_num, _utc
    from db import CollectUpload, CollectWindow, SessionLocal, utcnow
    db = SessionLocal()
    try:
        upload = CollectUpload(user_id=user_id, filename="auto_by_Kyarasu", days=None, added=0, duplicates=0,
                               meta=None, uploaded_at=utcnow())
        db.add(upload)
        db.flush()
        for r in rows:
            values = {k: parse_num(v) for k, v in r.items() if k}
            window = CollectWindow(user_id=user_id, window_start=_utc(r["window_start"]), window_end=_utc(r["window_end"]),
                                   coverage=values.get("coverage"), samples=int(values.get("samples") or 0),
                                   n_events=values.get("n_events"),
                                   speed=values.get("speed") if isinstance(values.get("speed"), (int, float)) else None,
                                   values=values, upload_id=upload.id)
            try:
                with db.begin_nested():
                    db.add(window)
                upload.added += 1
            except IntegrityError:
                upload.duplicates += 1
        db.commit()
    finally:
        db.close()


def send_new_windows_by_Kyarasu(user_id: str, import_to_hub=_import_to_hub) -> dict:
    """まだ扱っていない窓を、判定して、送る。{"sent": 件数, "skipped": {理由: 件数}} を返す"""
    with _state_lock:
        state = _load_state()
        handled = state.setdefault(user_id, {})
        fresh = [r for r in read_windows_by_Kyarasu(user_id) if r.get("window_start") and r["window_start"] not in handled]
        send, skipped = [], {}
        for row in fresh:
            reason = judge_window_by_Kyarasu(row)
            if reason is None:
                send.append(row)
            else:
                skipped[reason] = skipped.get(reason, 0) + 1
                handled[row["window_start"]] = reason
        if send:
            import_to_hub(user_id, send)                      # 失敗したら、ここで例外 → 次の機会にやり直す
            ml_forward.enqueue_windows_by_Kyarasu(user_id, [_with_numbers(r) for r in send])
            for row in send:
                handled[row["window_start"]] = "sent"
        STATE_FILE.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    if send:                                                  # 追加理由(林): 予測モードなら、予測にも送る(失敗しても、学習用の送信は止めない)
        try:
            predict_mode.send_for_prediction(user_id, [_with_numbers(r) for r in send])
        except Exception as error:
            print(f"[predict] {user_id}: 失敗: {error}", flush=True)
    if send or skipped:
        print(f"[sender] {user_id}: 送った {len(send)} 件 / 送らなかった {skipped}", flush=True)
    return {"sent": len(send), "skipped": skipped}


def _loop(user_id: str, stop: threading.Event) -> None:
    while True:
        try:
            send_new_windows_by_Kyarasu(user_id)
            ml_forward.flush_by_Kyarasu()
        except Exception as error:                            # 1回の失敗で、送信を止めない
            print(f"[sender] {user_id}: 失敗(次の機会にやり直します): {error}", flush=True)
        if stop.wait(INTERVAL_SEC):
            break


def start_sender_by_Kyarasu(user_id: str) -> None:
    """その人の窓を、一定間隔で送る見張りを始める(すでに動いていれば、何もしない)"""
    old = _threads.get(user_id)
    if old and old[0].is_alive():
        return
    stop = threading.Event()
    thread = threading.Thread(target=_loop, args=(user_id, stop), daemon=True, name=f"sender-{user_id}")
    _threads[user_id] = (thread, stop)
    thread.start()


def stop_sender_by_Kyarasu(user_id: str) -> None:
    """見張りを止める(止める前に、もう1回送る)"""
    entry = _threads.pop(user_id, None)
    if entry:
        entry[1].set()
        entry[0].join(timeout=INTERVAL_SEC + 5)
    try:
        send_new_windows_by_Kyarasu(user_id)
        ml_forward.flush_by_Kyarasu()
    except Exception as error:
        print(f"[sender] {user_id}: 最後の送信に失敗: {error}", flush=True)

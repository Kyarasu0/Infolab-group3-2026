"""寿司打の記録(data-hub-2 の DB)と、計測した窓(collect-2 の windows.csv)から、判定の学習・評価に使うサンプルを作る

1サンプル = 寿司打の1記録。
  特徴量: その記録の間に計測した窓の特徴量(feature_keys の順)。窓が複数にまたがるときは、打鍵が一番多い窓を使う
  ラベル : 終了後アンケートの「疲労(1〜5)」「ストレス(1〜5)」。どちらかが high_score 以上なら「異常」、そうでなければ「通常」
          (寿司打の結果(正しく打ったキーの数・ミスタイプ数など)は、本番の作業では手に入らないので、特徴量には入れない)
  作業のまとまり(sitting): 記録と記録の間が sitting_gap_min 分以内なら、同じまとまり(評価では、まとまりごとに分ける)

空欄の特徴量(打鍵が少なく計算できなかった値)は、使うサンプル全部の中央値で埋める。空欄が max_missing 個を超えるサンプルは、使わない。
使わなかったサンプルは、理由ごとに数えて report に残す。
"""
import csv
import json
import sqlite3
import statistics
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

FATIGUE_NAME, STRESS_NAME = "疲労(1〜5)", "ストレス(1〜5)"
CORRECT_NAME, MISS_NAME = "正しく打ったキーの数", "ミスタイプ数"       # 寿司打フォームの項目(ミス率 = ミス ÷ (正しく + ミス))


@dataclass
class Sample:
    session_id: int
    started: datetime
    ended: datetime
    fatigue: int
    stress: int
    abnormal: bool
    x: list                      # feature_keys の順の特徴量(空欄は埋めてある)
    n_events: float
    sitting: int = 0             # 作業のまとまりの番号(0から)
    imputed: int = 0             # 埋めた空欄の数


@dataclass
class SampleSet:
    samples: list
    feature_keys: list
    report: dict = field(default_factory=dict)


def _time(text: str) -> datetime:
    return datetime.fromisoformat(text)


def _number(value) -> Optional[float]:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if number != number else number


def _read_sessions(hub_db: Path) -> list:
    """終了した記録(終了後アンケートに、疲労とストレスの点数があるもの)を、開始の順に返す"""
    connection = sqlite3.connect(f"file:{hub_db}?mode=ro", uri=True)
    try:
        rows = connection.execute("SELECT id, collect_name, started_at, ended_at, values_json FROM sessions WHERE status='done' ORDER BY started_at, id").fetchall()
    finally:
        connection.close()
    sessions = []
    for session_id, user, started, ended, values_json in rows:
        values = {entry["base_name"]: entry["value"] for entry in json.loads(values_json or "[]")}
        correct, miss = _number(values.get(CORRECT_NAME)), _number(values.get(MISS_NAME))
        sessions.append({"id": session_id, "user": user, "started": _time(started), "ended": _time(ended) if ended else None,
                         "fatigue": values.get(FATIGUE_NAME), "stress": values.get(STRESS_NAME),
                         "correct": correct, "miss": miss,
                         "miss_rate": miss / (correct + miss) if correct is not None and miss is not None and correct + miss > 0 else None})
    return sessions


def _read_windows(dataset_dir: Path, user: str) -> list:
    """利用者の windows.csv を、全部の日付ぶん読む(開始・終了は、時刻に直す)"""
    windows = []
    for path in sorted((dataset_dir / user).glob("*/windows.csv")):
        with open(path, encoding="utf-8", newline="") as file:
            for row in csv.DictReader(file):
                if row.get("window_start") and row.get("window_end"):
                    windows.append({**row, "_start": _time(row["window_start"]), "_end": _time(row["window_end"]), "_folder": path.parent})
    return windows


def match_records(hub_db, dataset_dir, min_events: int = 10, report: dict = None) -> list:
    """記録ごとに、重なる窓を1つ探す(1つの窓は、1つの記録にしか使わない)。戻り値: [(記録, 窓)]。窓の "_folder" は、その windows.csv のあるフォルダ"""
    report = report if report is not None else {}
    for key in ("sessions", "no_score", "no_window", "idle"):
        report.setdefault(key, 0)
    windows_of, used_windows, matched = {}, set(), []
    for session in _read_sessions(Path(hub_db)):
        report["sessions"] += 1
        if session["fatigue"] is None or session["stress"] is None or session["ended"] is None:
            report["no_score"] += 1
            continue
        windows = windows_of.setdefault(session["user"], _read_windows(Path(dataset_dir), session["user"]))
        overlapping = [(i, w) for i, w in enumerate(windows)
                       if (session["user"], i) not in used_windows and w["_start"] < session["ended"] and w["_end"] > session["started"]]
        if not overlapping:
            report["no_window"] += 1
            continue
        index, window = max(overlapping, key=lambda pair: _number(pair[1].get("n_events")) or 0)
        if (_number(window.get("n_events")) or 0) < min_events:
            report["idle"] += 1
            continue
        used_windows.add((session["user"], index))
        matched.append((session, window))
    return matched


def load_samples(hub_db, dataset_dir, feature_keys: list, high_score: float = 4, min_events: int = 10,
                 max_missing: int = 3, sitting_gap_min: int = 30) -> SampleSet:
    """寿司打の記録から、サンプルの並び(開始の順)を作る"""
    # 1. 記録ごとに、重なる窓を探す
    report = {"too_many_missing": 0, "used": 0, "imputed_values": 0}
    candidates = match_records(hub_db, dataset_dir, min_events, report)

    # 2. 空欄は、使う記録全部の中央値で埋める(空欄が多すぎる記録は、使わない)
    raw = [[_number(window.get(key)) for key in feature_keys] for _, window in candidates]
    medians = [statistics.median([row[c] for row in raw if row[c] is not None] or [0.0]) for c in range(len(feature_keys))]
    samples, previous_end, sitting = [], None, -1
    for (session, window), row in zip(candidates, raw):
        missing = sum(value is None for value in row)
        if missing > max_missing:
            report["too_many_missing"] += 1
            continue
        if previous_end is None or session["started"] - previous_end > timedelta(minutes=sitting_gap_min):
            sitting += 1
        previous_end = session["ended"]
        report["imputed_values"] += missing
        samples.append(Sample(
            session_id=session["id"], started=session["started"], ended=session["ended"],
            fatigue=int(session["fatigue"]), stress=int(session["stress"]),
            abnormal=max(session["fatigue"], session["stress"]) >= high_score,
            x=[medians[c] if value is None else value for c, value in enumerate(row)],
            n_events=_number(window.get("n_events")) or 0, sitting=sitting, imputed=missing))
    report["used"] = len(samples)
    report["normal"] = sum(not s.abnormal for s in samples)
    report["abnormal"] = sum(s.abnormal for s in samples)
    report["sittings"] = sitting + 1
    return SampleSet(samples, list(feature_keys), report)


def load_folder_samples(dataset_dir, feature_keys: list, min_events: int = 10, max_missing: int = 3, sitting_gap_min: int = 30) -> SampleSet:
    """仕分けたフォルダ(<データ>/normal/ と /abnormal/。tools/sort_sushida.py が作る)から、サンプルを作る

    フォルダの名前が、そのままラベル(normal / abnormal)。点数・時刻は、各フォルダの records.csv から、特徴量は、windows.csv から読む。
    空欄の補完・まとまりの分け方は、load_samples と同じ。
    """
    dataset_dir = Path(dataset_dir)
    report = {"missing_folder": [], "no_window": 0, "idle": 0, "too_many_missing": 0, "used": 0, "imputed_values": 0}
    candidates = []                                                     # (ラベル, 記録の行, 窓の行)
    for label in ("normal", "abnormal"):
        listing = dataset_dir / label / "records.csv"
        if not listing.exists():
            report["missing_folder"].append(label)
            continue
        windows = {}
        for path in sorted((dataset_dir / label).glob("*/*/windows.csv")):
            with open(path, encoding="utf-8", newline="") as file:
                for row in csv.DictReader(file):
                    old = windows.get(row["window_start"])
                    if old is None or (_number(row.get("n_events")) or 0) > (_number(old.get("n_events")) or 0):
                        windows[row["window_start"]] = row
        with open(listing, encoding="utf-8", newline="") as file:
            for record in csv.DictReader(file):
                window = windows.get(record["window_start"])
                if window is None:
                    report["no_window"] += 1
                elif (_number(window.get("n_events")) or 0) < min_events:
                    report["idle"] += 1
                else:
                    candidates.append((label, record, window))
    candidates.sort(key=lambda item: _time(item[1]["started_at"]))

    raw = [[_number(window.get(key)) for key in feature_keys] for _, _, window in candidates]
    medians = [statistics.median([row[c] for row in raw if row[c] is not None] or [0.0]) for c in range(len(feature_keys))]
    samples, previous_end, sitting = [], None, -1
    for (label, record, window), row in zip(candidates, raw):
        missing = sum(value is None for value in row)
        if missing > max_missing:
            report["too_many_missing"] += 1
            continue
        started, ended = _time(record["started_at"]), _time(record["ended_at"])
        if previous_end is None or started - previous_end > timedelta(minutes=sitting_gap_min):
            sitting += 1
        previous_end = ended
        report["imputed_values"] += missing
        samples.append(Sample(
            session_id=int(record["session_id"]), started=started, ended=ended, fatigue=int(record["fatigue"]), stress=int(record["stress"]),
            abnormal=label == "abnormal", x=[medians[c] if value is None else value for c, value in enumerate(row)],
            n_events=_number(window.get("n_events")) or 0, sitting=sitting, imputed=missing))
    report.update({"used": len(samples), "normal": sum(not s.abnormal for s in samples), "abnormal": sum(s.abnormal for s in samples), "sittings": sitting + 1})
    return SampleSet(samples, list(feature_keys), report)

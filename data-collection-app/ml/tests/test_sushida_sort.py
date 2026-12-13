"""寿司打の記録を、点数で通常・異常のフォルダに仕分ける"""
import csv
import sqlite3

from scenarios.sushida_sort import sort_records
from scenarios.sushida_samples import load_samples
from tests.test_detection import KEYS, _make_data


def _add_events(windows_dir):
    """各窓に、打鍵を n_events 個(残した)と、除外した2個ずつ、書く"""
    folder = windows_dir / "tester" / "2026-12-13"
    windows = list(csv.DictReader(open(folder / "windows.csv", encoding="utf-8")))
    sessions = sqlite3.connect(folder.parents[2] / "hub.db").execute("SELECT id, started_at FROM sessions ORDER BY id").fetchall()
    from datetime import datetime, timedelta
    rows = []
    for window, (_, started) in zip(windows, sessions):
        start = datetime.fromisoformat(started) + timedelta(seconds=10)
        for i in range(int(float(window["n_events"])) + 2):
            rows.append({"time": (start + timedelta(seconds=i * 0.1)).isoformat(), "window_start": window["window_start"],
                         "peak_g": "0.2", "kept": "0" if i >= int(float(window["n_events"])) else "1", "removed_by": ""})
        window["n_events"] = str(int(float(window["n_events"])))
    for name, data in (("events.csv", rows), ("windows.csv", windows)):
        with open(folder / name, "w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=list(data[0]))
            writer.writeheader()
            writer.writerows(data)
    (folder / "raw").mkdir()
    for window in windows:
        (folder / "raw" / (window["window_start"][11:19].replace(":", "") + ".npz")).write_bytes(b"x")


def test_1だけを通常に_それ以外は異常に_コピーして仕分ける(tmp_path):
    hub, windows = _make_data(tmp_path, [6], shifted={2, 5})               # 2・5番は、疲労5(異常)
    _add_events(windows)
    report = sort_records(hub, windows, normal_max=1)
    assert report["normal_ids"] == [1, 3, 4, 6] and report["abnormal_ids"] == [2, 5]

    # 元は、そのまま残る(コピーなので)
    assert len(list(csv.DictReader(open(windows / "tester" / "2026-12-13" / "windows.csv", encoding="utf-8")))) == 6
    # 仕分け先は、元と同じ形で、その記録の分だけ
    normal = list(csv.DictReader(open(windows / "normal" / "tester" / "2026-12-13" / "windows.csv", encoding="utf-8")))
    abnormal = list(csv.DictReader(open(windows / "abnormal" / "tester" / "2026-12-13" / "windows.csv", encoding="utf-8")))
    assert len(normal) == 4 and len(abnormal) == 2
    events = list(csv.DictReader(open(windows / "abnormal" / "tester" / "2026-12-13" / "events.csv", encoding="utf-8")))
    assert {e["window_start"] for e in events} == {w["window_start"] for w in abnormal}
    assert sorted(p.name for p in (windows / "abnormal" / "tester" / "2026-12-13" / "raw").iterdir()) == sorted(
        w["window_start"][11:19].replace(":", "") + ".npz" for w in abnormal)

    # 記録の一覧: 点数・窓・残した打鍵の数
    records = list(csv.DictReader(open(windows / "abnormal" / "records.csv", encoding="utf-8")))
    assert [(r["session_id"], r["fatigue"], r["stress"]) for r in records] == [("2", "5", "1"), ("5", "5", "1")]
    assert all(r["events_kept"] == r["n_events"] for r in records)


def test_仕分けは何度やっても同じ_しきい値を変えると仕分けが変わる_仕分け先は読み込みに混ざらない(tmp_path):
    hub, windows = _make_data(tmp_path, [4], shifted={2})
    _add_events(windows)
    first = sort_records(hub, windows, normal_max=1)
    assert sort_records(hub, windows, normal_max=1) == first
    assert sort_records(hub, windows, normal_max=5)["abnormal_ids"] == []              # 5以下なら、全部通常
    assert len(list(csv.DictReader(open(windows / "normal" / "records.csv", encoding="utf-8")))) == 4
    assert not (windows / "abnormal").exists()                                          # 異常が無ければ、フォルダは作り直されて、残らない
    assert load_samples(hub, windows, KEYS).report["used"] == 4                          # 利用者のフォルダだけを読む(normal/ abnormal/ を、利用者と間違えない)


def test_仕分けたフォルダから_サンプルを作り_通常を1件ずつ外して評価できる(tmp_path):
    from scenarios.detection_runner import evaluate_leave_one_out, load_detection_scenario
    from scenarios.sushida_samples import load_folder_samples
    hub, windows = _make_data(tmp_path, [14], shifted={11, 12, 13})                      # 11〜13番が、大きくずれた異常
    _add_events(windows)
    sort_records(hub, windows, normal_max=1)

    sample_set = load_folder_samples(windows, KEYS)
    assert (sample_set.report["normal"], sample_set.report["abnormal"]) == (11, 3)
    assert [s.abnormal for s in sample_set.samples][10:13] == [True, True, True]
    assert sample_set.samples[0].fatigue == 1 and sample_set.samples[10].fatigue == 5

    scenario = load_detection_scenario("ae-only")
    assert scenario["evaluation_plan"] == "leave-one-out"
    scenario["parameters"] = {**scenario["parameters"], "epochs": 60, "anomaly_percentile": 90}
    result = evaluate_leave_one_out(sample_set, scenario)
    assert len(result["folds"]) == 11 and all(f["status"] == "evaluated" and f["train_units"] == 10 for f in result["folds"])
    assert result["metrics"]["n_normal"] == 11 and result["metrics"]["n_abnormal"] == 3
    assert result["metrics"]["roc_auc"] > 0.9 and result["metrics"]["detection_rate"] == 1.0
    abnormal = [u for u in result["units"] if u["abnormal"]]
    assert all(u["ratio_min"] <= u["ratio"] <= u["ratio_max"] for u in abnormal)         # 異常は、繰り返しの平均の値


def test_仕分けのフォルダが無ければ_理由を残し_通常が少なければ評価しない(tmp_path):
    from scenarios.detection_runner import evaluate_leave_one_out, load_detection_scenario
    from scenarios.sushida_samples import load_folder_samples
    hub, windows = _make_data(tmp_path, [6], shifted={4})
    _add_events(windows)
    assert load_folder_samples(windows, KEYS).report["missing_folder"] == ["normal", "abnormal"]       # まだ仕分けていない
    sort_records(hub, windows, normal_max=1)
    result = evaluate_leave_one_out(load_folder_samples(windows, KEYS), load_detection_scenario("ae-only"))
    assert all(f["status"] == "skipped" and "最低" in f["reason"] for f in result["folds"]) and result["units"] == []


def test_通常と異常の間の点数は_使わず_除外した記録の番号が分かる(tmp_path):
    hub, windows = _make_data(tmp_path, [6], shifted={2, 5})                             # 2・5番は、疲労5
    _add_events(windows)
    kept = sort_records(hub, windows, normal_max=1, abnormal_min=5)                      # 5以上が異常 → 2・5番は異常
    assert kept["abnormal_ids"] == [2, 5] and kept["excluded_ids"] == []
    report = sort_records(hub, windows, normal_max=1, abnormal_min=6)                    # 1より大きく6未満(=5)は、どちらでもない
    assert report["normal_ids"] == [1, 3, 4, 6] and report["abnormal_ids"] == [] and report["excluded_ids"] == [2, 5]
    assert not (windows / "abnormal").exists()
    assert len(list(csv.DictReader(open(windows / "normal" / "tester" / "2026-12-13" / "windows.csv", encoding="utf-8")))) == 4
    assert sort_records(hub, windows, normal_max=1)["excluded_ids"] == []                # 指定しなければ、従来どおり(除外なし)

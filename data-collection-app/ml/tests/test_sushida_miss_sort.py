"""寿司打の記録を、ミス率で、normal/(正常範囲)・middle/(中間)・abnormal/(多すぎ)に仕分ける"""
import csv
import json
import sqlite3

from scenarios.sushida_samples import load_folder_samples
from scenarios.sushida_sort import sort_by_miss_rate
from tests.test_detection import _make_data
from tests.test_sushida_sort import _add_events


def _set_misses(hub, counts: dict):
    """記録ごとに、(正しく打った数, ミス数) を、寿司打の項目として書く。counts に無い記録は、空欄のまま"""
    connection = sqlite3.connect(hub)
    for session_id, values_json in connection.execute("SELECT id, values_json FROM sessions").fetchall():
        values = json.loads(values_json)
        if session_id in counts:
            correct, miss = counts[session_id]
            values += [{"base_name": "正しく打ったキーの数", "value": correct}, {"base_name": "ミスタイプ数", "value": miss}]
        connection.execute("UPDATE sessions SET values_json=? WHERE id=?", (json.dumps(values, ensure_ascii=False), session_id))
    connection.commit()
    connection.close()


def test_ミス率で3つに分け_中間は別フォルダ_元は変えず_ミス率が分からない記録は使わない(tmp_path):
    hub, windows = _make_data(tmp_path, [14])
    _add_events(windows)
    # ミス率: 1=1.96%(正常) 2=4.76%(中間) 3=9.09%(多すぎ) 4=3.85%(正常) 5=6.54%(多すぎ) 6=ちょうど4%(正常) 7=ちょうど6%(多すぎ) 8は空欄
    _set_misses(hub, {1: (100, 2), 2: (100, 5), 3: (100, 10), 4: (100, 4), 5: (100, 7), 6: (96, 4), 7: (94, 6)})
    out = tmp_path / "sushida-miss-typing"
    report = sort_by_miss_rate(hub, windows, out, normal_max=0.04, abnormal_min=0.06)
    assert report["normal_ids"] == [1, 4, 6] and report["middle_ids"] == [2] and report["abnormal_ids"] == [3, 5, 7]
    assert 8 in report["unknown_ids"]
    # 仕分け先: 3つのフォルダ + README、元は、そのまま
    assert sorted(p.name for p in out.iterdir()) == ["README.txt", "abnormal", "middle", "normal"]
    assert not (windows / "normal").exists()
    assert "ミス率 4.0% 以下" in (out / "README.txt").read_text(encoding="utf-8")
    # 記録の一覧に、正しく打った数・ミス数・ミス率が入る
    rows = list(csv.DictReader(open(out / "abnormal" / "records.csv", encoding="utf-8")))
    assert [(r["session_id"], r["correct"], r["miss"], r["miss_rate"]) for r in rows][:2] == [("3", "100.0", "10.0", "0.0909"), ("5", "100.0", "7.0", "0.0654")]
    # 学習・評価に読むのは、normal/ と abnormal/ だけ(中間は、使わない)
    samples = load_folder_samples(out, ["speed", "speed_cv"])
    assert sorted(s.session_id for s in samples.samples) == [1, 3, 4, 5, 6, 7]
    assert [s.abnormal for s in sorted(samples.samples, key=lambda s: s.session_id)] == [False, True, False, True, False, True]


def test_何度やっても同じ_しきい値を変えると仕分けが変わる(tmp_path):
    hub, windows = _make_data(tmp_path, [4])
    _add_events(windows)
    _set_misses(hub, {1: (100, 2), 2: (100, 5), 3: (100, 10), 4: (100, 4)})
    out = tmp_path / "out"
    first = sort_by_miss_rate(hub, windows, out)
    assert sort_by_miss_rate(hub, windows, out) == first
    wide = sort_by_miss_rate(hub, windows, out, normal_max=0.05, abnormal_min=0.08)           # 4.76% も、正常範囲
    assert wide["normal_ids"] == [1, 2, 4] and wide["middle_ids"] == [] and wide["abnormal_ids"] == [3]
    assert not (out / "middle").exists()                                                      # 作り直すので、空になった中間のフォルダは、残らない

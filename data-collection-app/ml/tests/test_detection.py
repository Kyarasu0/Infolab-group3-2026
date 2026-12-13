"""判定だけのシナリオ(AE だけ・LSTM だけ): 寿司打のサンプル作り・単位・まとまり抜きの評価"""
import csv
import json
import sqlite3
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from scenarios import detection_runner
from scenarios.detection_runner import build_units, evaluate, list_detection_names, load_detection_scenario
from scenarios.scenario_markdown_parser import parse_scenario_markdown
from scenarios.sushida_samples import load_samples

KEYS = ["n_events", "speed", "speed_cv"]
JST = timezone(timedelta(hours=9))
START = datetime(2026, 12, 13, 10, 0, tzinfo=timezone.utc)


def _make_data(tmp_path, plan, shifted=(), missing_cv=(), no_score=()):
    """plan: まとまりごとの記録の数。shifted: 特徴量を大きくずらす(異常にする)記録の番号。戻り値: (DB, windows のフォルダ)"""
    hub = tmp_path / "hub.db"
    connection = sqlite3.connect(hub)
    connection.execute("CREATE TABLE sessions (id INTEGER PRIMARY KEY, collect_name TEXT, status TEXT, started_at TEXT, ended_at TEXT, values_json TEXT)")
    folder = tmp_path / "windows" / "tester" / "2026-12-13"
    folder.mkdir(parents=True)
    rng = np.random.default_rng(0)
    rows, session_id, clock = [], 0, START
    for count in plan:
        for _ in range(count):
            session_id += 1
            started, ended = clock, clock + timedelta(minutes=2)
            abnormal = session_id in shifted
            scores = [{"base_name": "疲労(1〜5)", "value": 5 if abnormal else 1}, {"base_name": "ストレス(1〜5)", "value": 1}]
            if session_id in no_score:
                scores = scores[:1]
            connection.execute("INSERT INTO sessions VALUES (?,?,?,?,?,?)", (session_id, "tester", "done", started.isoformat(), ended.isoformat(), json.dumps(scores, ensure_ascii=False)))
            shift = 6.0 if abnormal else 0.0
            rows.append({"window_start": started.astimezone(JST).isoformat(), "window_end": ended.astimezone(JST).isoformat(),
                         "n_events": 100 + rng.normal(0, 3) + 40 * shift, "speed": 4 + rng.normal(0, 0.1) + shift,
                         "speed_cv": "" if session_id in missing_cv else 0.6 + rng.normal(0, 0.02)})
            clock += timedelta(minutes=4)
        clock += timedelta(minutes=120)                      # まとまりの間を空ける
    connection.commit()
    connection.close()
    with open(folder / "windows.csv", "w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return hub, tmp_path / "windows"


def test_シナリオmdの_lstm_と_系列の長さ_を読める():
    scenario = parse_scenario_markdown("# x\n\n## データ\n- 系列の長さ: 4\n- 続きとみなす間隔(分): 20\n\n## パイプライン\n1. LSTM(latent_dim = 2)[input | features: normal_features, labels: null][output | anomaly_score]\n")
    assert scenario["pipeline"][0]["model"] == "lstm_autoencoder"
    assert scenario["data"]["sequence_length"] == 4 and scenario["data"]["sitting_gap_min"] == 20
    assert scenario["parameters"]["lstm_autoencoder"] == {"latent_dim": 2}


@pytest.mark.parametrize("line", ["- 系列の長さ: 0", "- 系列の長さ: 3.5", "- 続きとみなす間隔(分): abc"])
def test_系列の長さは_1以上の整数でないと断る(line):
    with pytest.raises(ValueError):
        parse_scenario_markdown(f"# x\n\n## データ\n{line}\n\n## パイプライン\n1. LSTM\n")


def test_用意した2つのシナリオを読める():
    assert list_detection_names() == ["ae-only", "lstm-only"]
    ae, lstm = load_detection_scenario("ae-only"), load_detection_scenario("lstm-only")
    assert (ae["model"], ae["sequence_length"]) == ("autoencoder", 1)
    assert (lstm["model"], lstm["sequence_length"]) == ("lstm_autoencoder", 3)
    assert lstm["parameters"]["hidden_size"] == 16 and lstm["parameters"]["latent_dim"] == 4          # 書いた値は上書き、書かない値は既定のJSON


def test_判定だけのシナリオは_モデルを1つだけ書く(tmp_path, monkeypatch):
    (tmp_path / "bad.md").write_text("# bad\n\n## データ\n- 特徴量: a\n\n## パイプライン\n1. AutoEncoder\n2. SVM[input | features: features, labels: fatigue_point]\n", encoding="utf-8")
    monkeypatch.setattr(detection_runner, "DETECTION_DIR", tmp_path)
    with pytest.raises(ValueError, match="1つだけ"):
        load_detection_scenario("bad")


def test_状態を当てる既存のシナリオの一覧には_判定だけのシナリオは出ない():
    from scenarios.scenario_loader import list_scenario_names
    assert not {"ae-only", "lstm-only"} & set(list_scenario_names())


def test_サンプル作り_ラベル_まとまり_空欄の補完_点数のない記録(tmp_path):
    hub, windows = _make_data(tmp_path, [4, 3], shifted={2}, missing_cv={1}, no_score={7})
    result = load_samples(hub, windows, KEYS, high_score=4)
    assert result.report["sessions"] == 7 and result.report["no_score"] == 1 and result.report["used"] == 6
    assert [s.session_id for s in result.samples] == [1, 2, 3, 4, 5, 6]
    assert [s.abnormal for s in result.samples] == [False, True, False, False, False, False]
    assert [s.sitting for s in result.samples] == [0, 0, 0, 0, 1, 1]                              # 2時間空くと、別のまとまり
    assert result.samples[0].imputed == 1 and 0.5 < result.samples[0].x[2] < 0.7                   # 空欄は、ほかの記録の中央値で埋まる
    assert result.report["imputed_values"] == 1


def test_窓が無い記録と_打鍵が少ない窓は使わない(tmp_path):
    hub, windows = _make_data(tmp_path, [3])
    path = windows / "tester" / "2026-12-13" / "windows.csv"
    rows = list(csv.DictReader(open(path, encoding="utf-8")))
    rows[0]["n_events"] = "3"                                                                      # 打鍵が少ない
    del rows[2]                                                                                    # 窓が無い
    with open(path, "w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    report = load_samples(hub, windows, KEYS, min_events=10).report
    assert (report["idle"], report["no_window"], report["used"]) == (1, 1, 1)


def test_単位_AEは1サンプル_LSTMは同じまとまりの中を1つずつずらした並び(tmp_path):
    hub, windows = _make_data(tmp_path, [4, 2], shifted={3})
    samples = load_samples(hub, windows, KEYS).samples
    ae = build_units(samples, "autoencoder", 1)
    assert len(ae) == 6 and ae[0].x.shape == (3,)
    lstm = build_units(samples, "lstm_autoencoder", 3)
    assert [u.session_ids for u in lstm] == [[1, 2, 3], [2, 3, 4]]                                 # 2記録のまとまりは、並びにならない
    assert [u.abnormal for u in lstm] == [True, True] and lstm[0].x.shape == (3, 3)                # 3番の記録を含む並びは、異常


@pytest.mark.parametrize("name", ["ae-only", "lstm-only"])
def test_まとまり抜きで評価でき_大きくずれた異常を見つける(tmp_path, name):
    hub, windows = _make_data(tmp_path, [10, 10, 10], shifted={13, 14, 15})
    scenario = load_detection_scenario(name)
    scenario["parameters"] = {**scenario["parameters"], "epochs": 60, "anomaly_percentile": 90}
    result = evaluate(load_samples(hub, windows, KEYS), scenario)
    assert all(fold["status"] == "evaluated" for fold in result["folds"])
    assert result["metrics"]["roc_auc"] > 0.9 and result["metrics"]["detection_rate"] > 0.5
    assert {tuple(unit["session_ids"]) for unit in result["units"] if unit["abnormal"]}                # 異常の単位が結果に残る
    assert all(unit["sitting"] == 1 for unit in result["units"] if unit["abnormal"])                    # 異常は、まとまり1にだけある


def test_通常の単位が足りない分割は_評価せず理由を残す(tmp_path):
    hub, windows = _make_data(tmp_path, [4, 4])
    scenario = load_detection_scenario("ae-only")
    result = evaluate(load_samples(hub, windows, KEYS), scenario)
    assert [fold["status"] for fold in result["folds"]] == ["skipped", "skipped"] and "最低" in result["folds"][0]["reason"]
    assert result["metrics"]["roc_auc"] is None and result["units"] == []


def test_異常が無ければ_検出率と_AUC_は出さず_誤検出率だけ出す(tmp_path):
    hub, windows = _make_data(tmp_path, [8, 8])
    scenario = load_detection_scenario("ae-only")
    scenario["parameters"] = {**scenario["parameters"], "epochs": 20}
    metrics = evaluate(load_samples(hub, windows, KEYS), scenario)["metrics"]
    assert metrics["n_abnormal"] == 0 and metrics["detection_rate"] is None and metrics["roc_auc"] is None
    assert metrics["false_alarm_rate"] is not None

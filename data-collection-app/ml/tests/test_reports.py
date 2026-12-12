"""実験のレポート(reports/ の md): 使ったデータ・前処理・モデル・評価方法・学習と評価の件数・結果"""
import numpy as np
import pytest

from experiments.recorder import record_reader, report_writer
from experiments.recorder.experiment_recorder import build_experiment, data_settings_of, execute_experiment
from scenarios import scenario_loader
from scenarios.scenario_loader import available_preprocessors, validate_scenario
from scenarios.scenario_markdown_parser import parse_scenario_markdown
from tests.synthetic_data import make_training_data

SETTINGS = {"dataset": "data-version1", "high_score": 4, "feature_keys": ["speed", "coverage"], "answers_as_svm_input": False, "unrelated": 1}


@pytest.fixture
def reports_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(record_reader, "RECORDS_DIR", tmp_path / "reports")
    return tmp_path / "reports"


@pytest.fixture
def data_path(tmp_path):
    data = make_training_data(6)
    path = tmp_path / "training_data.npz"
    np.savez(path, normal_x=data.normal_x, labeled_x=data.labeled_x, labels=data.labels)
    return path


@pytest.fixture
def record(reports_dir, data_path):
    experiment = build_experiment("04-raw-svm-baseline", "kfold-5", None, data_path, data_settings=data_settings_of(SETTINGS))
    return execute_experiment(experiment, make_training_data(6), note="テスト")


def test_記録と同じ名前で_JSONとmdのレポートが並ぶ(reports_dir, record):
    assert sorted(path.name for path in reports_dir.iterdir()) == [f"{record['id']}.json", f"{record['id']}.md"]
    assert record_reader.get_report(record["id"]).startswith("# 実験レポート: 04-raw-svm-baseline")
    with pytest.raises(KeyError):
        record_reader.get_report("../../secrets")


def test_分割ごとの学習と評価の件数が記録に残る(record):
    for fold in record["folds"]:
        train, test = fold["data"]["train"], fold["data"]["test"]
        assert train["windows"] + test["windows"] == 360 and test["normal"] + test["abnormal"] == test["windows"]
        assert sum(test["by_state"].values()) == test["abnormal"]
    assert record["data"]["total"] == {"windows": 360, "normal": 200, "abnormal": 160, "by_state": {"fatigue": 80, "stress": 80}}
    assert record["data"]["settings"] == {key: SETTINGS[key] for key in ("dataset", "high_score", "feature_keys", "answers_as_svm_input")}


def test_レポートに_データ_前処理_モデル_評価方法_件数_結果が書かれる(reports_dir, record):
    text = (reports_dir / f"{record['id']}.md").read_text(encoding="utf-8")
    for expected in [
        "## 1. 使ったデータ", "データセット: data-version1", "高いとみなす点: 疲労かストレスのスコアが 4 以上", "特徴量: 2個(speed, coverage)",
        "全体の件数: 360窓(通常 200・56% / 異常 160・44%)", "異常の内訳: 疲労 80窓(50%)、ストレス 80窓(50%)",
        "## 2. 前処理", "使った前処理関数: **なし**", "使える前処理関数(`preprocessing/`): なし",
        "## 3. モデル", "| 1 | SVM | features | fatigue_point, stress_point | state |", "kernel = rbf",
        "## 4. 評価方法", "方法: k分割交差検証", "分割数 k: 5", "乱数の種: 0",
        "## 5. 学習と評価の件数(窓)", "学習 : 評価 = 288 : 72", "学習 80%・評価 20%", "### 学習側", "### 評価側",
        "| 1 | 72 | 40(56%) | 32(44%) | 疲労 16(50%) / ストレス 16(50%) |",
        "## 6. 結果", "正解率(`accuracy`)", "平均 ± 標準偏差", "## 7. 同じ条件でやり直すには",
    ]:
        assert expected in text, expected
    assert text.count("| 1 | 288 |") == 1 and text.count("| 5 | 72 |") == 1            # 分割ごとの行が、学習側・評価側に1つずつ


def test_前処理関数を使ったら_レポートに書かれる(reports_dir, data_path, tmp_path, monkeypatch):
    preprocessing = tmp_path / "preprocessing"
    preprocessing.mkdir()
    (preprocessing / "remove_outliers.py").write_text("", encoding="utf-8")
    (preprocessing / "_helpers.py").write_text("", encoding="utf-8")
    monkeypatch.setattr(scenario_loader, "PREPROCESSING_DIR", preprocessing)
    assert available_preprocessors() == ["remove_outliers"]
    scenario = {**parse_scenario_markdown("# a\n\n## 前処理\n- 関数: remove_outliers\n\n## パイプライン\n1. SVM"), "name": "x"}
    validate_scenario(scenario)
    text = report_writer.build_report({
        "id": "r", "created_at": "t", "run_key": "k" * 64, "scenario": "x", "pipeline": [{"model": "svm"}], "parameters": {"svm": {}},
        "evaluation_plan": {"name": "kfold-5", "method": "kfold", "k": 5, "seed": 0}, "data": {"sha256": "a" * 64, "normal_count": 1, "labeled_count": 1,
        "feature_count": 1, "label_counts": {"stress": 1}}, "preprocessing": {"used": scenario["preprocessing"], "written_in_scenario": True, "available": available_preprocessors()}})
    assert "使った前処理関数: remove_outliers" in text and "使える前処理関数(`preprocessing/`): remove_outliers" in text


def test_古い記録でも_レポートを作れ_足りない情報は記録なしと書く():
    text = report_writer.build_report({
        "id": "old", "created_at": "t", "run_key": "k" * 64, "scenario": "s", "pipeline": [{"model": "svm"}], "parameters": {"svm": {"C": 1}},
        "evaluation_plan": {"name": "holdout-30", "method": "holdout", "test_ratio": 0.3, "seed": 0},
        "data": {"sha256": "a" * 64, "normal_count": 10, "labeled_count": 20, "feature_count": 3, "label_counts": {"stress": 10, "fatigue": 10}},
        "folds": [{"fold": 1, "metrics": {"accuracy": 0.9}}], "summary": {"accuracy": {"mean": 0.9, "std": 0.0}}})
    assert "前処理関数: 記録なし" in text and "分割ごとの件数が残っていない" in text and "評価に使う割合: 30%" in text
    assert "ストレス 10" in text and "0.900 ± 0.000" in text


# ---------------- md の「## 前処理」 ----------------
BASE = "# a\n\n{section}\n## パイプライン\n1. SVM\n"


def test_前処理は_なし_と_名前の並びを書け_書かなければ入らない():
    parse = lambda section: parse_scenario_markdown(BASE.format(section=section))
    assert parse("## 前処理\n- 関数: なし\n")["preprocessing"] == []
    assert parse("## 前処理\n- 関数: standardize, remove_outliers\n")["preprocessing"] == ["standardize", "remove_outliers"]
    assert "preprocessing" not in parse("")


@pytest.mark.parametrize("line", ["- 方法: なし", "- 関数: a-b", "- 関数: なし, a", "関数: a"])
def test_前処理の書き方がおかしいと断る(line):
    with pytest.raises(ValueError):
        parse_scenario_markdown(BASE.format(section=f"## 前処理\n{line}\n"))


def test_存在しない前処理関数は断る(tmp_path, monkeypatch):
    monkeypatch.setattr(scenario_loader, "PREPROCESSING_DIR", tmp_path / "none")
    scenario = parse_scenario_markdown(BASE.format(section="## 前処理\n- 関数: standardize\n"))
    with pytest.raises(ValueError, match="standardize"):
        validate_scenario(scenario)
    validate_scenario(parse_scenario_markdown(BASE.format(section="## 前処理\n- 関数: なし\n")))

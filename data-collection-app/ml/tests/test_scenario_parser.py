import pytest

from scenarios.scenario_loader import list_scenario_names, load_scenario
from scenarios.scenario_markdown_parser import parse_scenario_markdown

SAMPLE_MARKDOWN = """# sample
説明の文

- 乖離ゲート: なし

## パイプライン
1. AE(latent_dim = 8, hidden_layers = 3)
2. SVM(C = 3, kernel = rbf, class_weight = null, probability = true, gamma = 0.5) <- latent
3. Clustering
"""


def test_mdから説明と設定と引数と入力を読める():
    scenario = parse_scenario_markdown(SAMPLE_MARKDOWN)
    assert scenario == {
        "description": "説明の文",
        "anomaly_gate": False,
        "parameters": {
            "autoencoder": {"latent_dim": 8, "hidden_layers": 3},
            "svm": {"C": 3, "kernel": "rbf", "class_weight": None, "probability": True, "gamma": 0.5},
        },
        "pipeline": [
            {"model": "autoencoder"},
            {"model": "svm", "input": "latent"},
            {"model": "clustering"},
        ],
    }


def test_書いた順がそのままパイプラインの順になる():
    scenario = parse_scenario_markdown(SAMPLE_MARKDOWN)
    assert [stage["model"] for stage in scenario["pipeline"]] == ["autoencoder", "svm", "clustering"]


def test_既存の4シナリオがJSON時代と同じ内容で読める():
    assert list_scenario_names() == [
        "01-decoded-to-svm", "02-latent-to-svm", "03-residual-to-svm", "04-raw-svm-baseline"]
    latent = load_scenario("02-latent-to-svm")
    assert latent["anomaly_gate"] is True
    assert latent["parameters"] == {"autoencoder": {"latent_dim": 4, "hidden_layers": 2}}
    assert latent["pipeline"] == [
        {"model": "autoencoder"}, {"model": "svm", "input": "latent"}, {"model": "clustering", "input": "latent"}]
    baseline = load_scenario("04-raw-svm-baseline")
    assert "anomaly_gate" not in baseline and "parameters" not in baseline
    assert baseline["pipeline"] == [{"model": "svm", "input": "raw"}, {"model": "clustering", "input": "raw"}]


@pytest.mark.parametrize("markdown, expected_message", [
    ("# x\n", "パイプライン"),
    ("# x\n## パイプライン\n1. Foo\n", "3行目: 未知のモデルです"),
    ("# x\n## パイプライン\n1. SVM(C)\n", "3行目: 引数は"),
    ("# x\n## パイプライン\nSVM\n", "3行目: 「1. モデル名"),
    ("# x\n- 乖離ゲート: たぶん\n## パイプライン\n1. SVM\n", "2行目: 乖離ゲート は"),
    ("# x\n- 色: 赤\n## パイプライン\n1. SVM\n", "2行目: 未知の設定"),
    ("# x\n## パイプライン\n1. SVM(C = 1)\n2. SVM(C = 2)\n", "4行目: svm の引数が"),
])
def test_誤りは行番号つきのエラーになる(markdown, expected_message):
    with pytest.raises(ValueError, match=expected_message):
        parse_scenario_markdown(markdown)

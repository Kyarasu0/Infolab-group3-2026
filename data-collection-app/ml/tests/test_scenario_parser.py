import pytest

from scenarios.scenario_loader import list_scenario_names, load_scenario, uses_answers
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


def test_既存の4シナリオが読め_学習側が読む入力は今までと同じ():
    assert list_scenario_names() == [
        "01-decoded-to-svm", "02-latent-to-svm", "03-residual-to-svm", "04-raw-svm-baseline", "05-dagmm-to-svm", "06-ae-only"]
    latent = load_scenario("02-latent-to-svm")
    assert latent["anomaly_gate"] is True
    assert latent["parameters"] == {"autoencoder": {"latent_dim": 4, "hidden_layers": 2}}
    assert [(stage["model"], stage.get("input")) for stage in latent["pipeline"]] == [
        ("autoencoder", None), ("svm", "latent"), ("clustering", "latent")]
    assert latent["data"] == {"high_score": 4}      # データセットは書かない = いつもの DB
    baseline = load_scenario("04-raw-svm-baseline")
    assert "anomaly_gate" not in baseline and "parameters" not in baseline
    assert [(stage["model"], stage.get("input")) for stage in baseline["pipeline"]] == [("svm", "raw"), ("clustering", "raw")]


def test_入出力の書き方を読める():
    scenario = load_scenario("01-decoded-to-svm")
    autoencoder, svm, clustering = scenario["pipeline"]
    assert autoencoder["io"] == {"features": ["normal_features"], "labels": None,
                                 "outputs": ["latent", "decoded", "residual", "anomaly_score"]}
    assert svm["io"] == {"features": ["decoded"], "labels": ["fatigue_point", "stress_point"], "outputs": ["state"]}
    assert clustering["io"]["labels"] is None      # labels: null は、教師なし


def _pipeline(*lines):
    return "# t\n\n## パイプライン\n" + "\n".join(lines) + "\n"


@pytest.mark.parametrize("lines, message", [
    (["1. SVM[input | features: features, labels: null]"], "SVM には labels が必要"),
    (["1. AE[input | features: normal_features, labels: fatigue_point]"], "教師なし"),
    (["1. SVM[input | features: features, fatigue_point, labels: fatigue_point, stress_point]"], "両方にあります"),
    (["1. SVM[input | features: features, labels: mood]"], "labels に書ける列"),
    (["1. SVM[input | features: latent, labels: fatigue_point]"], "前のモデルの output にありません"),
    (["1. SVM[input | features: normal_features, labels: fatigue_point]"], "通常の窓だけでは"),
    (["1. AE[input | features: normal_features, labels: null][output | state]"], "output に書けるのは"),
    (["1. AE[input | features: normal_features, labels: null][output | latent]", "2. SVM <- latent[input | features: latent, labels: fatigue_point]"], "形で書いてください"),
    (["1. SVM[input | labels: fatigue_point]"], "features"),
])
def test_入出力の書き間違いは_行番号つきのエラー(lines, message):
    with pytest.raises(ValueError, match=message):
        parse_scenario_markdown(_pipeline(*lines))


def test_前のモデルのoutputは_次のモデルのfeaturesに名前で渡せる():
    scenario = parse_scenario_markdown(_pipeline(
        "1. AE[input | features: normal_features, labels: null][output | latent]",
        "2. SVM[input | features: latent, labels: fatigue_point][output | state]"))
    assert scenario["pipeline"][1]["input"] == "latent"


def test_データの区画を読め_書き間違いはエラー():
    text = "# t\n\n## データ\n- データセット: data-version2\n- 高いとみなす点: 3.5\n- 特徴量: speed, coverage\n\n## パイプライン\n1. SVM\n"
    assert parse_scenario_markdown(text)["data"] == {"dataset": "data-version2", "high_score": 3.5, "features": ["speed", "coverage"]}
    for bad in ("../secret.db", "/etc/x.db"):
        with pytest.raises(ValueError, match="相対パス"):
            parse_scenario_markdown(text.replace("data-version2", bad))
    assert parse_scenario_markdown(text.replace("data-version2", "my-folder/me.db"))["data"]["dataset"] == "my-folder/me.db"
    with pytest.raises(ValueError, match="未知の設定"):
        parse_scenario_markdown(text.replace("特徴量:", "損失関数:"))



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


def test_featuresに答えの列を書くと_答えを入力にするシナリオになる():
    from functions import process_loader
    apply = process_loader.load_process("01_selection_layer").apply_scenario
    plain = load_scenario("01-decoded-to-svm")
    assert not uses_answers(plain)
    with_answers = parse_scenario_markdown(
        "# t\n\n## データ\n- 高いとみなす点: 3\n- 特徴量: speed, coverage\n\n## パイプライン\n"
        "1. SVM[input | features: features, fatigue_point, labels: stress_point]\n")
    assert uses_answers(with_answers)
    settings = apply({"high_score": 4, "feature_keys": ["a"]}, with_answers)
    assert settings == {"high_score": 3, "feature_keys": ["speed", "coverage"], "answers_as_svm_input": True}

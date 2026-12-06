"""シナリオのmdを読み、scenario_loader が扱うシナリオの辞書にする

書き方:
    # シナリオ名
    説明の文(複数行でもよい)

    - 乖離ゲート: あり

    ## パイプライン
    1. AutoEncoder(latent_dim = 4, hidden_layers = 2)
    2. SVM(C = 3, kernel = rbf) <- latent
"""
import re

MODEL_ALIASES = {
    "autoencoder": "autoencoder",
    "ae": "autoencoder",
    "svm": "svm",
    "clustering": "clustering",
}
PIPELINE_HEADING = "パイプライン"
ANOMALY_GATE_SETTING = "乖離ゲート"
GATE_VALUES = {"あり": True, "なし": False}

PIPELINE_LINE = re.compile(
    r"^\d+\.\s*(?P<model>[A-Za-z_]+)\s*(?:\((?P<arguments>.*)\))?\s*(?:<-\s*(?P<input>[A-Za-z_]+))?\s*$")
SETTING_LINE = re.compile(r"^-\s*(?P<key>[^:：]+)[:：]\s*(?P<value>.+)$")
INTEGER_TEXT = re.compile(r"^[+-]?\d+$")
FLOAT_TEXT = re.compile(r"^[+-]?(\d+\.\d*|\.\d+|\d+)([eE][+-]?\d+)?$")


def parse_scenario_markdown(text: str) -> dict:
    """mdの文字列を、description / anomaly_gate / parameters / pipeline を持つ辞書にする"""
    # 1. 行を「説明・設定」と「パイプライン」の2つの区画に分ける
    header_lines, pipeline_lines = _split_sections(text)

    # 2. 各区画を読む
    scenario = _parse_header(header_lines)
    scenario["parameters"], scenario["pipeline"] = _parse_pipeline(pipeline_lines)

    # 3. 値が無い項目は、辞書に入れない(JSON時代と同じ形にする)
    if not scenario["parameters"]:
        del scenario["parameters"]
    return scenario


def _split_sections(text: str) -> tuple:
    header_lines = []
    pipeline_lines = []
    in_pipeline = False

    for line_number, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if line.startswith("## "):
            in_pipeline = line[3:].strip() == PIPELINE_HEADING
            continue
        if not line:
            continue
        (pipeline_lines if in_pipeline else header_lines).append((line_number, line))

    if not pipeline_lines:
        raise ValueError(f"「## {PIPELINE_HEADING}」の下に、モデルを1つ以上書いてください")
    return header_lines, pipeline_lines


def _parse_header(header_lines: list) -> dict:
    scenario = {}
    description_lines = []

    for line_number, line in header_lines:
        if line.startswith("# "):
            continue
        if line.startswith("-"):
            scenario.update(_parse_setting(line_number, line))
        else:
            description_lines.append(line)

    scenario = {"description": "".join(description_lines), **scenario}
    return scenario


def _parse_setting(line_number: int, line: str) -> dict:
    match = SETTING_LINE.match(line)
    if not match:
        raise ValueError(f"{line_number}行目: 設定は「- 名前: 値」の形で書いてください: {line}")

    key = match["key"].strip()
    value = match["value"].strip()
    if key != ANOMALY_GATE_SETTING:
        raise ValueError(f"{line_number}行目: 未知の設定です: {key}")
    if value not in GATE_VALUES:
        raise ValueError(f"{line_number}行目: {key} は「あり」か「なし」で書いてください: {value}")
    return {"anomaly_gate": GATE_VALUES[value]}


def _parse_pipeline(pipeline_lines: list) -> tuple:
    parameters = {}
    pipeline = []

    for line_number, line in pipeline_lines:
        # 1. 「番号. モデル名(引数) <- 入力」の形に分ける
        match = PIPELINE_LINE.match(line)
        if not match:
            raise ValueError(f"{line_number}行目: 「1. モデル名(引数) <- 入力」の形で書いてください: {line}")
        model = _resolve_model(line_number, match["model"])

        # 2. 引数があれば、モデルごとのパラメータに入れる(同じモデルは1回だけ)
        arguments = _parse_arguments(line_number, match["arguments"] or "")
        if arguments:
            if model in parameters:
                raise ValueError(f"{line_number}行目: {model} の引数が、2回書かれています")
            parameters[model] = arguments

        # 3. 入力を指定したときだけ、input を入れる
        stage = {"model": model}
        if match["input"]:
            stage["input"] = match["input"]
        pipeline.append(stage)

    return parameters, pipeline


def _resolve_model(line_number: int, written_name: str) -> str:
    model = MODEL_ALIASES.get(written_name.lower())
    if model is None:
        raise ValueError(f"{line_number}行目: 未知のモデルです: {written_name}")
    return model


def _parse_arguments(line_number: int, arguments_text: str) -> dict:
    arguments = {}
    for argument_text in filter(None, (part.strip() for part in arguments_text.split(","))):
        name, separator, value_text = argument_text.partition("=")
        if not separator or not name.strip() or not value_text.strip():
            raise ValueError(f"{line_number}行目: 引数は「名前 = 値」の形で書いてください: {argument_text}")
        arguments[name.strip()] = _parse_value(value_text.strip())
    return arguments


def _parse_value(value_text: str):
    """文字列を、整数・小数・真偽・null・文字列のどれかにする"""
    lowered = value_text.lower()
    if lowered in ("true", "false"):
        return lowered == "true"
    if lowered in ("null", "none"):
        return None
    if INTEGER_TEXT.match(value_text):
        return int(value_text)
    if FLOAT_TEXT.match(value_text):
        return float(value_text)
    return value_text.strip("\"'")

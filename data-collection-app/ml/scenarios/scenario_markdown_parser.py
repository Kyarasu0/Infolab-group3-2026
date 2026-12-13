"""シナリオのmdを読み、scenario_loader が扱うシナリオの辞書にする

書き方:
    # シナリオ名
    説明の文(複数行でもよい)

    - 乖離ゲート: あり

    ## データ
    - データセット: data-version1/ml_kyarasu.db
    - 高いとみなす点: 4

    ## 評価
    - 計画: kfold-5

    ## 前処理
    - 関数: なし

    ## パイプライン
    1. AutoEncoder(latent_dim = 4, hidden_layers = 2)[input | features: normal_features, labels: null][output | latent, decoded]
    2. SVM(C = 3, kernel = rbf)[input | features: latent, labels: fatigue_point, stress_point][output | state]

「## 前処理」の「関数」は、preprocessing/ の前処理関数の名前(カンマ区切り)か、「なし」。省略すると、使わない(レポートに「なし」と残る)。
「## 評価」の「計画」は、experiments/evaluation_plans/ の名前(k分割交差検証だけ選べる)。省略すると、process_settings.json の値(kfold-5)。
[input | ...][output | ...] は省略できる。省略したときは、検査も入出力の記録もしない。
`<- latent` は、`[input | features: latent]` の短い書き方(古い書き方。残してある)。
"""
import re

MODEL_ALIASES = {
    "autoencoder": "autoencoder",
    "ae": "autoencoder",
    "lstm_autoencoder": "lstm_autoencoder",       # 窓の並び(系列)を見る AE。scenarios/detection/ の「判定だけ」のシナリオで使う
    "lstm": "lstm_autoencoder",
    "dagmm": "dagmm",
    "svm": "svm",
    "clustering": "clustering",
}
PIPELINE_HEADING = "パイプライン"
DATA_HEADING = "データ"
EVALUATION_HEADING = "評価"
PREPROCESSING_HEADING = "前処理"
PREPROCESSING_SETTING = "関数"
NO_PREPROCESSING = "なし"
EVALUATION_PLAN_SETTING = "計画"
DATASET_SETTING = "データセット"
HIGH_SCORE_SETTING = "高いとみなす点"
DATA_FEATURES_SETTING = "特徴量"
SEQUENCE_LENGTH_SETTING = "系列の長さ"      # LSTM に入れる、窓の並びの長さ(判定だけのシナリオで使う)
SITTING_GAP_SETTING = "続きとみなす間隔(分)"  # 記録と記録の間が、これ以内なら、同じ作業の続き(寿司打の記録を、並びにするとき)

# features に書ける、はじめからある名前と、答えの列(labels に書ける列でもある)
UNSUPERVISED_MODELS = ("autoencoder", "dagmm", "lstm_autoencoder")      # 答え(labels)を使わないモデル
BASE_FEATURES = {"features": "raw", "normal_features": "normal"}    # 書いた名前 → 学習側の特徴量の名前
LABEL_COLUMNS = ("fatigue_point", "stress_point")
# モデルごとの、output に書ける名前
MODEL_OUTPUTS = {
    "autoencoder": ("latent", "decoded", "residual", "anomaly_score"),
    "dagmm": ("anomaly_score",),
    "lstm_autoencoder": ("anomaly_score",),
    "svm": ("state",),
    "clustering": ("subtype",),
}
ANOMALY_GATE_SETTING = "乖離ゲート"
GATE_VALUES = {"あり": True, "なし": False}

PIPELINE_LINE = re.compile(
    r"^\d+\.\s*(?P<model>[A-Za-z_]+)\s*(?:\((?P<arguments>[^\[\]]*)\))?\s*"
    r"(?:\[\s*input\s*\|(?P<io_input>[^\]]*)\])?\s*(?:\[\s*output\s*\|(?P<io_output>[^\]]*)\])?\s*"
    r"(?:<-\s*(?P<input>[A-Za-z_]+))?\s*$")
INPUT_KEY = re.compile(r"\b(features|labels)\s*:")
SETTING_LINE = re.compile(r"^-\s*(?P<key>[^:：]+)[:：]\s*(?P<value>.+)$")
FUNCTION_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
PLAN_NAME = re.compile(r"^[A-Za-z0-9_-]+$")
INTEGER_TEXT = re.compile(r"^[+-]?\d+$")
FLOAT_TEXT = re.compile(r"^[+-]?(\d+\.\d*|\.\d+|\d+)([eE][+-]?\d+)?$")


def parse_scenario_markdown(text: str) -> dict:
    """mdの文字列を、description / anomaly_gate / parameters / pipeline を持つ辞書にする"""
    # 1. 行を「説明・設定」と「パイプライン」の2つの区画に分ける
    header_lines, data_lines, evaluation_lines, preprocessing_lines, pipeline_lines = _split_sections(text)

    # 2. 各区画を読む
    scenario = _parse_header(header_lines)
    if data_lines:
        scenario["data"] = _parse_data(data_lines)
    if evaluation_lines:
        scenario.update(_parse_evaluation(evaluation_lines))
    if preprocessing_lines:
        scenario.update(_parse_preprocessing(preprocessing_lines))
    scenario["parameters"], scenario["pipeline"] = _parse_pipeline(pipeline_lines)

    # 3. 値が無い項目は、辞書に入れない(JSON時代と同じ形にする)
    if not scenario["parameters"]:
        del scenario["parameters"]
    return scenario


def _split_sections(text: str) -> tuple:
    sections = {"header": [], DATA_HEADING: [], EVALUATION_HEADING: [], PREPROCESSING_HEADING: [], PIPELINE_HEADING: []}
    current = "header"

    for line_number, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if line.startswith("## "):
            current = line[3:].strip()
            if current not in sections:
                raise ValueError(f"{line_number}行目: 未知の区画です(「{DATA_HEADING}」「{EVALUATION_HEADING}」「{PREPROCESSING_HEADING}」「{PIPELINE_HEADING}」のどれか): {current}")
            continue
        if not line:
            continue
        sections[current].append((line_number, line))

    if not sections[PIPELINE_HEADING]:
        raise ValueError(f"「## {PIPELINE_HEADING}」の下に、モデルを1つ以上書いてください")
    return sections["header"], sections[DATA_HEADING], sections[EVALUATION_HEADING], sections[PREPROCESSING_HEADING], sections[PIPELINE_HEADING]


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


def _parse_data(data_lines: list) -> dict:
    """「## データ」の区画: データセット・高いとみなす点・特徴量の列"""
    data = {}
    for line_number, line in data_lines:
        match = SETTING_LINE.match(line)
        if not match:
            raise ValueError(f"{line_number}行目: 設定は「- 名前: 値」の形で書いてください: {line}")
        key, value = match["key"].strip(), match["value"].strip()
        if key == DATASET_SETTING:
            if value.startswith(("/", "\\")) or ".." in value.replace("\\", "/").split("/"):
                raise ValueError(f"{line_number}行目: データセットは、data/ からの相対パスで書いてください(/ で始めたり .. を含めたりできません): {value}")
            data["dataset"] = value
        elif key == HIGH_SCORE_SETTING:
            if not FLOAT_TEXT.match(value):
                raise ValueError(f"{line_number}行目: {key} は数で書いてください: {value}")
            data["high_score"] = float(value) if "." in value else int(value)
        elif key == DATA_FEATURES_SETTING:
            data["features"] = _split_names(value)
        elif key in (SEQUENCE_LENGTH_SETTING, SITTING_GAP_SETTING):
            if not INTEGER_TEXT.match(value) or int(value) < 1:
                raise ValueError(f"{line_number}行目: {key} は、1以上の整数で書いてください: {value}")
            data["sequence_length" if key == SEQUENCE_LENGTH_SETTING else "sitting_gap_min"] = int(value)
        else:
            raise ValueError(f"{line_number}行目: 「{DATA_HEADING}」に、未知の設定があります: {key}")
    return data


def _parse_evaluation(evaluation_lines: list) -> dict:
    """「## 評価」の区画: 評価計画の名前(中身は experiments/evaluation_plans/ のJSON)"""
    evaluation = {}
    for line_number, line in evaluation_lines:
        match = SETTING_LINE.match(line)
        if not match:
            raise ValueError(f"{line_number}行目: 設定は「- 名前: 値」の形で書いてください: {line}")
        key, value = match["key"].strip(), match["value"].strip()
        if key != EVALUATION_PLAN_SETTING:
            raise ValueError(f"{line_number}行目: 「{EVALUATION_HEADING}」に、未知の設定があります: {key}")
        if not PLAN_NAME.match(value):
            raise ValueError(f"{line_number}行目: {key} は、評価計画の名前(英数字と - _)で書いてください: {value}")
        evaluation["evaluation_plan"] = value
    return evaluation


def _parse_preprocessing(preprocessing_lines: list) -> dict:
    """「## 前処理」の区画: 使う前処理関数の名前(「なし」なら、使わない=空の並び)"""
    preprocessing = {}
    for line_number, line in preprocessing_lines:
        match = SETTING_LINE.match(line)
        if not match:
            raise ValueError(f"{line_number}行目: 設定は「- 名前: 値」の形で書いてください: {line}")
        key, value = match["key"].strip(), match["value"].strip()
        if key != PREPROCESSING_SETTING:
            raise ValueError(f"{line_number}行目: 「{PREPROCESSING_HEADING}」に、未知の設定があります: {key}")
        names = [] if value == NO_PREPROCESSING else _split_names(value)
        if NO_PREPROCESSING in names or any(not FUNCTION_NAME.match(name) for name in names):
            raise ValueError(f"{line_number}行目: {key} は、前処理関数の名前(英数字と _)をカンマで区切るか、「{NO_PREPROCESSING}」だけにしてください: {value}")
        preprocessing["preprocessing"] = names
    return preprocessing


def _split_names(text: str) -> list:
    return [name for name in (part.strip() for part in text.split(",")) if name]


def _parse_input(line_number: int, text: str) -> tuple:
    """「features: a, b, labels: x, y」を、(特徴量の名前の並び, 答えの列の並び または None)にする"""
    keys = list(INPUT_KEY.finditer(text))
    if not keys or text[:keys[0].start()].strip():
        raise ValueError(f"{line_number}行目: [input | features: ..., labels: ...] の形で書いてください: {text.strip()}")
    found = {}
    for position, key in enumerate(keys):
        end = keys[position + 1].start() if position + 1 < len(keys) else len(text)
        if key[1] in found:
            raise ValueError(f"{line_number}行目: input の {key[1]} が、2回書かれています")
        found[key[1]] = _split_names(text[key.end():end])
    if not found.get("features"):
        raise ValueError(f"{line_number}行目: input には、features を1つ以上書いてください")
    labels = found.get("labels")
    if labels is None or labels == ["null"]:
        return found["features"], None
    if "null" in labels:
        raise ValueError(f"{line_number}行目: labels は、null か、列の名前で書いてください")
    return found["features"], labels


def _check_stage_io(line_number: int, model: str, features: list, labels, outputs: list, available: set) -> str:
    """入出力の書き方を検査し、学習側が使う特徴量の名前(raw / latent など)を返す"""
    # 1. 答えの列を、問題データにも答えにも書いたら、リーク(答えを入力に使う)になるので断る
    for column in (labels or []):
        if column not in LABEL_COLUMNS:
            raise ValueError(f"{line_number}行目: labels に書ける列は {', '.join(LABEL_COLUMNS)} です: {column}")
        if column in features:
            raise ValueError(f"{line_number}行目: {column} が features と labels の両方にあります(答えを入力に使うことになります)")

    # 2. モデルに合った labels か(SVM は教師あり、AE は教師なし)
    if model == "svm" and not labels:
        raise ValueError(f"{line_number}行目: SVM には labels が必要です(labels: null は書けません)")
    if model in UNSUPERVISED_MODELS and labels:
        raise ValueError(f"{line_number}行目: {model} は教師なしなので、labels は null にしてください")

    # 3. features に書ける名前: はじめからある名前、答えの列、前のモデルの output
    sources = []
    for name in features:
        if name in LABEL_COLUMNS:
            continue
        if name not in BASE_FEATURES and name not in available:
            raise ValueError(f"{line_number}行目: features の {name} は、前のモデルの output にありません")
        sources.append(name)
    if len(sources) != 1:
        raise ValueError(f"{line_number}行目: features には、入力のもと(features・normal_features・前のモデルの output)を1つだけ書いてください")
    if model not in UNSUPERVISED_MODELS and sources[0] == "normal_features":
        raise ValueError(f"{line_number}行目: {model} は、通常の窓だけでは学習できません(features か、前のモデルの output にしてください)")
    if model in UNSUPERVISED_MODELS and sources[0] not in BASE_FEATURES:
        raise ValueError(f"{line_number}行目: {model} の features は、features か normal_features にしてください")

    # 4. output に書ける名前
    for name in outputs:
        if name not in MODEL_OUTPUTS[model]:
            raise ValueError(f"{line_number}行目: {model} の output に書けるのは {', '.join(MODEL_OUTPUTS[model])} です: {name}")
    return BASE_FEATURES.get(sources[0], sources[0])


def _parse_pipeline(pipeline_lines: list) -> tuple:
    parameters = {}
    pipeline = []
    available = set()      # 前のモデルが出した名前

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

        # 3. 入力を指定したときだけ、input を入れる([input | ...] は、学習側が読む input にも写す)
        stage = {"model": model}
        if match["input"]:
            stage["input"] = match["input"]
        outputs = _split_names(match["io_output"] or "")
        if match["io_input"] is not None or match["io_output"] is not None:
            features, labels = ([], None) if match["io_input"] is None else _parse_input(line_number, match["io_input"])
            for name in outputs:
                if name not in MODEL_OUTPUTS[model]:
                    raise ValueError(f"{line_number}行目: {model} の output に書けるのは {', '.join(MODEL_OUTPUTS[model])} です: {name}")
            if match["io_input"] is not None:
                source = _check_stage_io(line_number, model, features, labels, outputs, available)
                if match["input"]:
                    raise ValueError(f"{line_number}行目: 「<-」と [input | ...] は、一緒に書けません")
                if model not in UNSUPERVISED_MODELS:
                    stage["input"] = source
            stage["io"] = {"features": features, "labels": labels, "outputs": outputs}
            available.update(outputs)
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

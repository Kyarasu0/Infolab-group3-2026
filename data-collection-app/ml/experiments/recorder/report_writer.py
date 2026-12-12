"""実験の記録から、人が読む md のレポートを作る(どのデータ・前処理・モデル・評価方法で、何割ずつで評価して、どんな結果だったか)

レポートは、記録のJSONと同じ名前で、reports/ に置く(例: reports/2026-12-13-101500-04-raw-svm-baseline-1a2b3c4d.md)。
"""
from pathlib import Path

from models.common import load_json

CONCEPT_DIR = Path(__file__).resolve().parents[2] / "3-Shared" / "concept"
MODEL_LABELS = {"autoencoder": "AE(オートエンコーダー)", "dagmm": "DAGMM", "svm": "SVM", "clustering": "クラスタリング"}
METHOD_LABELS = {"kfold": "k分割交差検証", "holdout": "ホールドアウト(1回だけ分ける)"}


def _labels(file_name: str) -> dict:
    return {item["name"]: item["label"] for item in load_json(CONCEPT_DIR / file_name)}


def _percent(count, total) -> str:
    return f"{count / total * 100:.0f}%" if total else "-"


def _number(value) -> str:
    return "-" if value is None else (f"{value:.3f}" if isinstance(value, float) else str(value))


def _mean(values: list) -> float:
    return sum(values) / len(values) if values else 0.0


def write_report(record: dict, path) -> Path:
    """記録(dict)から md のレポートを書いて、そのパスを返す"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(build_report(record), encoding="utf-8")
    return path


def build_report(record: dict) -> str:
    # 1. 見出し順に、節を作る
    sections = [
        _header(record), _data_section(record), _preprocessing_section(record), _models_section(record),
        _evaluation_section(record), _counts_section(record), _results_section(record), _reproduction_section(record),
    ]
    return "\n\n".join(section.rstrip() for section in sections) + "\n"


def _header(record: dict) -> str:
    lines = [f"# 実験レポート: {record['scenario']}", "",
             f"- 記録ID: `{record['id']}`", f"- 日時: {record['created_at']}",
             f"- 実行キー: `{record['run_key'][:12]}`(同じ条件なら同じ値)"]
    if record.get("git_commit"):
        lines.append(f"- コミット: `{record['git_commit']}`")
    if record.get("note"):
        lines.append(f"- メモ: {record['note']}")
    plan = record["evaluation_plan"]
    data = record["data"]
    windows = data["total"]["windows"] if "total" in data else data["normal_count"] + data["labeled_count"]
    lines.append(f"- 一言で: {windows}窓のデータを、{METHOD_LABELS.get(plan['method'], plan['method'])}"
                 + (f"(k = {plan['k']})" if plan["method"] == "kfold" else "") + "で評価した")
    return "\n".join(lines)


def _data_section(record: dict) -> str:
    data, states = record["data"], _labels("states.json")
    settings = data.get("settings", {})
    lines = ["## 1. 使ったデータ", ""]
    lines.append(f"- データセット: {settings['dataset'] if settings.get('dataset') else 'いつものデータベース(取り込み済みの窓と答え)'}")
    lines.append(f"- データのハッシュ(sha256): `{data['sha256'][:16]}`(データが変わると、変わる)")
    if "high_score" in settings:
        lines.append(f"- 高いとみなす点: 疲労かストレスのスコアが {settings['high_score']} 以上")
    if settings.get("feature_keys"):
        lines.append(f"- 特徴量: {len(settings['feature_keys'])}個({', '.join(settings['feature_keys'])})")
    else:
        lines.append(f"- 特徴量: {data['feature_count']}個")
    if "answers_as_svm_input" in settings:
        lines.append(f"- 答え(疲労・ストレスのスコア)をSVMの入力に: {'する' if settings['answers_as_svm_input'] else 'しない'}")
    total = data.get("total")
    if total:
        lines.append(f"- 全体の件数: {total['windows']}窓(通常 {total['normal']}・{_percent(total['normal'], total['windows'])} / 異常 {total['abnormal']}・{_percent(total['abnormal'], total['windows'])})")
        lines.append("- 異常の内訳: " + "、".join(f"{states.get(state, state)} {count}窓({_percent(count, total['abnormal'])})" for state, count in total["by_state"].items()))
    else:
        lines.append(f"- 全体の件数: 通常 {data['normal_count']}窓 / ラベル付き {data['labeled_count']}窓({', '.join(f'{states.get(k, k)} {v}' for k, v in data['label_counts'].items())})")
    return "\n".join(lines)


def _preprocessing_section(record: dict) -> str:
    info = record.get("preprocessing")
    lines = ["## 2. 前処理", ""]
    if info is None:
        lines.append("- 前処理関数: 記録なし(この記録を作った時点では、レポートに前処理を残していなかった)")
    else:
        if info["used"]:
            lines.append(f"- 使った前処理関数: {', '.join(info['used'])}")
        else:
            lines.append("- 使った前処理関数: **なし**" + ("" if info["written_in_scenario"] else "(シナリオに「## 前処理」を書いていないので、使っていない)"))
        lines.append(f"- 使える前処理関数(`preprocessing/`): {', '.join(info['available']) if info['available'] else 'なし(前処理関数のフォルダは、まだ無い)'}")
    lines += ["- モデルの中で行っている処理(前処理関数ではない):",
              "  - 標準化: AE・SVM・クラスタリングは、それぞれ、学習データの特徴量ごとの平均・標準偏差で標準化してから学習する",
              "  - 欠損(null): 予測のとき、学習データの列ごとの中央値で埋める"]
    return "\n".join(lines)


def _models_section(record: dict) -> str:
    pipeline, parameters = record["pipeline"], record["parameters"]
    lines = ["## 3. モデル", "", "| 順 | モデル | 入力 | 答え(labels) | 出力 |", "|---|---|---|---|---|"]
    for number, stage in enumerate(pipeline, start=1):
        io = stage.get("io", {})
        features = ", ".join(io.get("features", [])) or stage.get("input", "raw")
        labels = ", ".join(io.get("labels") or []) or "なし(教師なし)"
        outputs = ", ".join(io.get("outputs", [])) or "-"
        lines.append(f"| {number} | {MODEL_LABELS.get(stage['model'], stage['model'])} | {features} | {labels} | {outputs} |")
    lines += ["", "使ったパラメータ(既定値 + シナリオ・実行時の上書き):", ""]
    for model in dict.fromkeys(stage["model"] for stage in pipeline):
        values = parameters.get(model, {})
        lines.append(f"- {MODEL_LABELS.get(model, model)}: " + (", ".join(f"{key} = {value}" for key, value in values.items()) or "なし"))
    return "\n".join(lines)


def _evaluation_section(record: dict) -> str:
    plan, data = record["evaluation_plan"], record["data"]
    lines = ["## 4. 評価方法", "", f"- 評価計画: `{plan['name']}`" + (f"({plan['description']})" if plan.get("description") else ""),
             f"- 方法: {METHOD_LABELS.get(plan['method'], plan['method'])}"]
    if plan["method"] == "kfold":
        lines.append(f"- 分割数 k: {plan['k']}(データを k 個に分け、1個を評価・残りを学習に使う。評価に使う1個を替えて、k 回繰り返す)")
        lines.append(f"- 状態の比率: {'そろえて分ける(層化)' if plan.get('stratified', True) else 'そろえない'}")
    else:
        lines.append(f"- 評価に使う割合: {plan['test_ratio'] * 100:.0f}%")
    lines.append(f"- 乱数の種: {plan['seed']}")
    lines.append("- 分け方: 通常の窓と、ラベル付きの窓(異常)を、別々に分ける")
    if "grouped" in data:
        lines.append(f"- 作業単位: {'同じ作業の窓は、同じ分割に入れる(似た窓が学習側と評価側に混ざらない)' if data['grouped'] else '作業の情報が無いので、窓ごとに分ける(似た窓が、学習側と評価側に混ざることがある)'}")
    return "\n".join(lines)


def _side(counts: dict, states: dict) -> list:
    """1分割の、片側(学習 or 評価)の件数を、表の行の値にする"""
    windows = counts["windows"]
    parts = [str(windows), f"{counts['normal']}({_percent(counts['normal'], windows)})", f"{counts['abnormal']}({_percent(counts['abnormal'], windows)})"]
    parts.append(" / ".join(f"{states.get(state, state)} {count}({_percent(count, counts['abnormal'])})" for state, count in counts["by_state"].items()) or "-")
    return parts


def _counts_section(record: dict) -> str:
    folds, states = record.get("folds", []), _labels("states.json")
    lines = ["## 5. 学習と評価の件数(窓)", ""]
    if not folds or "data" not in folds[0]:
        return "\n".join(lines + ["- 記録なし(この記録には、分割ごとの件数が残っていない)"])
    train_total, test_total = (_mean([fold["data"][side]["windows"] for fold in folds]) for side in ("train", "test"))
    lines.append(f"- 学習 : 評価 = {train_total:.0f} : {test_total:.0f}(1分割あたりの平均。学習 {_percent(train_total, train_total + test_total)}・評価 {_percent(test_total, train_total + test_total)})")
    for side, title in (("train", "学習側"), ("test", "評価側")):
        lines += ["", f"### {title}(異常の内訳は、異常の中での割合)", "",
                  "| 分割 | 窓 | 通常 | 異常 | 異常の内訳 |", "|---|---|---|---|---|"]
        for fold in folds:
            lines.append(f"| {fold['fold']} | " + " | ".join(_side(fold["data"][side], states)) + " |")
        mean_counts = {"windows": round(_mean([f["data"][side]["windows"] for f in folds]), 1),
                       "normal": round(_mean([f["data"][side]["normal"] for f in folds]), 1),
                       "abnormal": round(_mean([f["data"][side]["abnormal"] for f in folds]), 1),
                       "by_state": {state: round(_mean([f["data"][side]["by_state"].get(state, 0) for f in folds]), 1)
                                    for state in sorted({s for f in folds for s in f["data"][side]["by_state"]})}}
        lines.append("| **平均** | " + " | ".join(_side(mean_counts, states)) + " |")
    return "\n".join(lines)


def _results_section(record: dict) -> str:
    metrics, folds, summary = _labels("metrics.json"), record.get("folds", []), record.get("summary", {})
    lines = ["## 6. 結果", ""]
    header = ["指標"] + [f"分割{fold['fold']}" for fold in folds] + ["平均 ± 標準偏差"]
    lines += ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    for name, label in metrics.items():
        if name not in summary:
            continue
        stat = summary[name]
        cells = [_number(fold["metrics"].get(name)) for fold in folds]
        lines.append(f"| {label}(`{name}`) | " + " | ".join(cells) + " | " + ("-" if stat is None else f"{stat['mean']:.3f} ± {stat['std']:.3f}") + " |")
    if "seconds" in record:
        lines += ["", f"- かかった時間: {record['seconds']}秒"]
    return "\n".join(lines)


def _reproduction_section(record: dict) -> str:
    return "\n".join(["## 7. 同じ条件でやり直すには", "",
                      f"- シナリオ `{record['scenario']}`・評価計画 `{record['evaluation_plan']['name']}`・上のパラメータ・同じデータ(ハッシュが同じ)・コミット"
                      + (f" `{record['git_commit']}`" if record.get("git_commit") else ""),
                      f"- 同じ条件の実行は、実行キー `{record['run_key'][:12]}` で見つかる(`POST /api/experiments/run` は、同じキーの記録があれば、再実行しない)"])

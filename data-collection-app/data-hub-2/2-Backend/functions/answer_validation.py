"""アンケート(開始前・終了後)の各項目の答えを検査する(特徴量の種類ごと)"""
import math

from functions.errors import Invalid

TEXT_MAX = 2000
SCALE_RANGE = (1, 5)
PHASE_LABELS = {"before": "開始前", "after": "終了後"}


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _check_value(feature: dict, value):
    """1項目の答えを検査して、保存する形にする(おかしければ、理由の文字を ValueError で投げる)"""
    kind, name = feature["kind"], feature["name"]
    if kind == "text":
        if value is None:
            return ""
        if not isinstance(value, str) or len(value) > TEXT_MAX:
            raise ValueError(f"「{name}」は、{TEXT_MAX}文字までの文章にしてください")
        return value.strip()
    if value is None or value == "":
        raise ValueError(f"「{name}」に答えてください")
    if kind == "scale":
        if not _is_number(value) or value != int(value) or not SCALE_RANGE[0] <= value <= SCALE_RANGE[1]:
            raise ValueError(f"「{name}」は、{SCALE_RANGE[0]}〜{SCALE_RANGE[1]}の整数で答えてください")
        return int(value)
    if kind == "number":
        if not _is_number(value):
            raise ValueError(f"「{name}」は、数で答えてください")
        minimum, maximum = feature["min_value"], feature["max_value"]
        if (minimum is not None and value < minimum) or (maximum is not None and value > maximum):
            low = "" if minimum is None else f"{minimum:g}"
            high = "" if maximum is None else f"{maximum:g}"
            raise ValueError(f"「{name}」は、{low}〜{high} の範囲で答えてください")
        return value
    if kind == "choice":
        if value not in feature["options"]:
            raise ValueError(f"「{name}」は、選択肢({'、'.join(feature['options'])})から選んでください")
        return value
    raise ValueError(f"「{name}」の種類が分かりません: {kind}")


def validate_answers(features: list, values: dict, phase: str) -> list:
    """アンケートの特徴量の順に、答えを検査して、[{feature_id, base_name, name, phase, kind, unit, value}] にする(全部の問題点を、まとめて知らせる)

    name は、特徴量の名前に、アンケートの名前を付けたもの(例: 疲労(開始前)・疲労(終了後))。同じ特徴量を両方のアンケートに入れても、区別できる。
    """
    # 1. このアンケートにない項目への答えは、断る
    known = {str(feature["id"]) for feature in features}
    unknown = [key for key in values if key not in known]
    if unknown:
        raise Invalid(f"{PHASE_LABELS[phase]}アンケートにない項目の答えが、入っています: {', '.join(unknown)}")

    # 2. 特徴量の順に、1つずつ検査する(おかしい項目は、全部集める)
    checked, problems = [], []
    for feature in features:
        try:
            value = _check_value(feature, values.get(str(feature["id"])))
        except ValueError as error:
            problems.append(f"{PHASE_LABELS[phase]}アンケート: {error}")
            continue
        checked.append({"feature_id": feature["id"], "base_name": feature["name"], "name": f"{feature['name']}({PHASE_LABELS[phase]})",
                        "phase": phase, "kind": feature["kind"], "unit": feature["unit"], "value": value})
    if problems:
        raise Invalid(" / ".join(problems))
    return checked

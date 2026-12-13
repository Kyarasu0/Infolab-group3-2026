"""判定だけのシナリオ(scenarios/detection/)を、寿司打のデータで動かして、結果を表にして出す

使い方(ml/ で): .venv/bin/python tools/run_detection.py --hub-db <data-hub-2.db> --dataset-dir <寿司打の windows.csv のあるフォルダ> [--scenario ae-only ...]
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scenarios.detection_runner import evaluate, list_detection_names, load_detection_scenario
from scenarios.sushida_samples import load_samples


def _percent(value) -> str:
    return "-" if value is None else f"{value * 100:.0f}%"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hub-db", required=True, help="data-hub-2 の DB(sessions を読む)")
    parser.add_argument("--dataset-dir", required=True, help="windows.csv のあるフォルダ(<利用者>/<日付>/windows.csv の1つ上)")
    parser.add_argument("--scenario", action="append", help="動かすシナリオ(省略すると、全部)")
    args = parser.parse_args()

    for name in args.scenario or list_detection_names():
        scenario = load_detection_scenario(name)
        data = scenario["data"]
        sample_set = load_samples(args.hub_db, args.dataset_dir, data["features"], data.get("high_score", 4),
                                  sitting_gap_min=data.get("sitting_gap_min", 30))
        result = evaluate(sample_set, scenario)
        print(f"\n=== {name}({scenario['model']}、系列の長さ {scenario['sequence_length']}) ===")
        print("サンプル:", sample_set.report)
        for fold in result["folds"]:
            print("  まとまり", fold["sitting"], fold["status"], {k: v for k, v in fold.items() if k not in ("sitting", "status")})
        m = result["metrics"]
        print(f"通常 {m['n_normal']}単位 / 異常 {m['n_abnormal']}単位 | 異常の検出 {_percent(m['detection_rate'])}"
              f" | 通常の誤検出 {_percent(m['false_alarm_rate'])} | 平均の正解率 {_percent(m['balanced_accuracy'])}"
              f" | ROC-AUC {'-' if m['roc_auc'] is None else f'{m['roc_auc']:.2f}'}")
        for unit in sorted(result["units"], key=lambda u: -u["ratio"]):
            print(f"  記録{unit['session_ids']} まとまり{unit['sitting']} {'異常' if unit['abnormal'] else '通常'} 閾値の{unit['ratio']:.2f}倍 {'→ 異常と判定' if unit['flagged'] else ''}")


if __name__ == "__main__":
    main()

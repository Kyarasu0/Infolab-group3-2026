"""寿司打の記録を、疲労・ストレスの点数で、normal/ と abnormal/ のフォルダに仕分ける(コピー。元は変えない)

使い方(ml/ で): .venv/bin/python tools/sort_sushida.py --hub-db <data-hub-2.db> --dataset-dir data/sushida-version1 [--normal-max 2] [--abnormal-min 3]
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scenarios.sushida_sort import sort_records


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hub-db", required=True, help="data-hub-2 の DB(読むだけ)")
    parser.add_argument("--dataset-dir", required=True, help="寿司打のデータのフォルダ(<利用者>/<日付>/windows.csv の1つ上)")
    parser.add_argument("--normal-max", type=int, default=2, help="疲労もストレスも、この点以下なら通常(既定: 2)")
    parser.add_argument("--abnormal-min", type=int, default=3, help="疲労かストレスが、この点以上なら異常(既定: 3)。--normal-max との間に点数があれば、その記録は使わない(既定の 2 と 3 では、間は無い)")
    args = parser.parse_args()
    report = sort_records(args.hub_db, args.dataset_dir, args.normal_max, abnormal_min=args.abnormal_min)
    print("記録:", {k: report[k] for k in ("sessions", "no_score", "no_window", "idle")})
    print(f"通常(疲労・ストレスとも {report['normal_max']} 以下): {report['normal']}件 {report['normal_ids']}")
    print(f"異常(どちらかが {report['abnormal_min']} 以上): {report['abnormal']}件 {report['abnormal_ids']}")
    print(f"使わない(中間の点数): {len(report['excluded_ids'])}件 {report['excluded_ids']}")


if __name__ == "__main__":
    main()

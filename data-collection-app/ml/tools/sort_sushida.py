"""寿司打の記録を、疲労・ストレスの点数で、normal/ と abnormal/ のフォルダに仕分ける(コピー。元は変えない)

使い方(ml/ で): .venv/bin/python tools/sort_sushida.py --hub-db <data-hub-2.db> --dataset-dir data/sushida-version1 [--normal-max 1]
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
    parser.add_argument("--normal-max", type=int, default=1, help="疲労もストレスも、この点以下なら通常(既定: 1)")
    args = parser.parse_args()
    report = sort_records(args.hub_db, args.dataset_dir, args.normal_max)
    print("記録:", {k: report[k] for k in ("sessions", "no_score", "no_window", "idle")})
    print(f"通常(疲労・ストレスとも {report['normal_max']} 以下): {report['normal']}件 {report['normal_ids']}")
    print(f"異常(どちらかが {report['normal_max']} より大きい): {report['abnormal']}件 {report['abnormal_ids']}")


if __name__ == "__main__":
    main()

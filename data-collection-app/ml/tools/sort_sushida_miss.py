"""寿司打の記録を、ミス率で、normal/(正常範囲)・middle/(中間・使わない)・abnormal/(多すぎ)に仕分ける(コピー。元は変えない)

使い方(ml/ で): .venv/bin/python tools/sort_sushida_miss.py --hub-db <data-hub-2.db> --dataset-dir data/sushida-version1 --out-dir data/sushida-miss-typing [--normal-max 0.04] [--abnormal-min 0.06]
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scenarios.sushida_sort import sort_by_miss_rate


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hub-db", required=True, help="data-hub-2 の DB(読むだけ)")
    parser.add_argument("--dataset-dir", required=True, help="寿司打のデータのフォルダ(<利用者>/<日付>/windows.csv の1つ上。読むだけ)")
    parser.add_argument("--out-dir", default="data/sushida-miss-typing", help="仕分け先(既定: data/sushida-miss-typing)")
    parser.add_argument("--normal-max", type=float, default=0.04, help="ミス率が、この値以下なら正常範囲(既定: 0.04 = 4%%)")
    parser.add_argument("--abnormal-min", type=float, default=0.06, help="ミス率が、この値以上なら多すぎ(既定: 0.06 = 6%%)")
    args = parser.parse_args()
    report = sort_by_miss_rate(args.hub_db, args.dataset_dir, args.out_dir, args.normal_max, args.abnormal_min)
    print("記録:", {k: report[k] for k in ("sessions", "no_score", "no_window", "idle")}, "ミス率が分からない:", report["unknown_ids"])
    print(f"正常範囲(ミス率 {report['normal_max']:.1%} 以下): {report['normal']}件 {report['normal_ids']}")
    print(f"中間(使わない): {report['middle']}件 {report['middle_ids']}")
    print(f"多すぎ(ミス率 {report['abnormal_min']:.1%} 以上): {report['abnormal']}件 {report['abnormal_ids']}")
    print(f"仕分け先: {args.out_dir}")


if __name__ == "__main__":
    main()

"""仕分けた寿司打のフォルダ(normal/ abnormal/)から、ml の学習(画面の「学習」)が読める .db を作る

使い方(ml/ で): .venv/bin/python tools/sushida_to_db.py [--dataset-dir data/sushida-version1] [--out data/sushida-version1/ml_sushida.db]
(先に tools/sort_sushida.py で仕分ける。新しい記録が増えたら、仕分けと、これを、もう一度実行する)
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scenarios.sushida_db import build_db


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-dir", default="data/sushida-version1")
    parser.add_argument("--out", default="data/sushida-version1/ml_sushida.db")
    args = parser.parse_args()
    count = build_db(args.dataset_dir, args.out)
    print(f"{args.out} を作りました: 通常 {count['normal']}件・異常 {count['abnormal']}件(窓が見つからなかった記録: {count['no_window']}件)")


if __name__ == "__main__":
    main()

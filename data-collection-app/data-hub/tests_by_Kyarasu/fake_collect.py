"""collect.py の代わり(試験用)。start / stop が呼ばれたことを、印のファイルに残す"""
import sys
from pathlib import Path

command = sys.argv[1]
Path(__file__).with_name(f"called_{command}.txt").write_text(" ".join(sys.argv[1:]), encoding="utf-8")

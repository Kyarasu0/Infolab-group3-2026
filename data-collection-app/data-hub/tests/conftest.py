"""林が足した部分のテストの共通設定（data-hub/ の中のファイルを import できるようにする。DB は一時のものを使う）"""
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("DATABASE_URL", f"sqlite:///{tempfile.mkdtemp()}/test.db")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

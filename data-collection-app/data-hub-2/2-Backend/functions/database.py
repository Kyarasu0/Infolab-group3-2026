"""SQLite(data/data-hub-2.db)の接続と、テーブルの作成

リクエストごとに接続を開き、終わったら、成功なら保存(commit)、失敗なら取り消し(rollback)して閉じる。
"""
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from functions import backend_settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (                 -- 利用者(data-hub の利用者の登録と同じ形)。user_id は、計測データのフォルダ名になる
    user_id TEXT PRIMARY KEY,
    display_name TEXT NOT NULL DEFAULT '',
    active INTEGER NOT NULL DEFAULT 1,             -- 参加中か(0 の人は、スタートで選べない)
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS environments (           -- 計測の環境(センサの貼り方・机・PC などのまとまり)。名前は、重ならない
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    sensor TEXT NOT NULL DEFAULT 'adxl345',        -- 使うセンサ(adxl345 / adxl355)
    note TEXT NOT NULL DEFAULT '',                 -- 置き場所・机・PC などの説明
    active INTEGER NOT NULL DEFAULT 1,             -- 使っているか(0 のものは、選べなくなる。削除はしない)
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS environment_calibrations (   -- 環境ごとの、計測の準備(静止+タイピング)の結果。基準は、使えるものの直近の中央値
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    environment_id INTEGER NOT NULL REFERENCES environments(id) ON DELETE CASCADE,
    session_id INTEGER,                            -- どの作業の準備か
    measured_at TEXT NOT NULL,
    usable INTEGER NOT NULL,                       -- 基準に使えるか(タイピングの基準が取れ、ノイズが大きすぎない)
    values_json TEXT NOT NULL                      -- collect.py の calibration(閾値・ノイズ・重力・大きさの上限・周波数の範囲など)
);
CREATE TABLE IF NOT EXISTS environment_thresholds (   -- 環境の閾値(閾値決めの寿司打から collect.py tune で探した結果)。applied = 1 の最新が、使う閾値
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    environment_id INTEGER NOT NULL REFERENCES environments(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    applied INTEGER NOT NULL DEFAULT 0,
    result_json TEXT NOT NULL                      -- collect.py tune の結果(閾値・各回の比・計測に渡す基準 reference)
);
CREATE TABLE IF NOT EXISTS features (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL,                            -- scale / number / choice / text
    options TEXT NOT NULL DEFAULT '[]',            -- choice の選択肢(JSON)
    min_value REAL,                                -- number の最小・最大(なければ NULL)
    max_value REAL,
    unit TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS forms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    data_folder TEXT NOT NULL UNIQUE,              -- ml/data/ の中の、このフォームの保存先のフォルダ名
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS form_features (          -- フォームに入れた特徴量(アンケートごとに、position の順)
    form_id INTEGER NOT NULL REFERENCES forms(id) ON DELETE CASCADE,
    feature_id INTEGER NOT NULL REFERENCES features(id) ON DELETE RESTRICT,
    phase TEXT NOT NULL CHECK (phase IN ('before', 'after')),     -- before = 開始前アンケート、after = 終了後アンケート
    position INTEGER NOT NULL,
    PRIMARY KEY (form_id, feature_id, phase)       -- 同じ特徴量を、開始前と終了後の両方に入れてよい
);
CREATE TABLE IF NOT EXISTS sessions (               -- 作業1回(スタート → 作業終わり → 各項目の入力)
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    form_id INTEGER NOT NULL REFERENCES forms(id) ON DELETE CASCADE,
    form_name TEXT NOT NULL,
    collect_name TEXT NOT NULL,                    -- collect.py の --name(計測データのフォルダ名)
    environment_id INTEGER,                        -- 選んだ環境(選ばなければ NULL)
    status TEXT NOT NULL,                          -- measuring / answering / done / cancelled
    collect_enabled INTEGER NOT NULL,              -- 計測(collect.py)を動かしたか
    features_json TEXT NOT NULL,                   -- スタートしたときの、フォームの特徴量 {"before": [...], "after": [...]}(あとで編集しても、この作業の項目は変わらない)
    before_values_json TEXT NOT NULL DEFAULT '[]', -- スタートのときに答えた、開始前アンケート
    started_at TEXT NOT NULL,
    ended_at TEXT,
    answered_at TEXT,
    values_json TEXT                               -- 記録した答え(開始前 → 終了後。答えた時点の特徴量の名前つき)
);
CREATE INDEX IF NOT EXISTS sessions_form ON sessions(form_id, status);
"""

_initialized: set = set()


def now_text() -> str:
    """いまの時刻(UTC、秒まで)。例: 2026-12-13T10:00:00+00:00"""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def connect():
    # 1. 接続を開く(行を、列の名前で読めるようにし、外部キーを有効にする)
    path = backend_settings.DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")

    # 2. 初めて使うファイルなら、テーブルを作る
    if str(path) not in _initialized:
        connection.executescript(SCHEMA)
        if "data_folder" not in {row[1] for row in connection.execute("PRAGMA table_info(forms)")}:
            connection.close()
            raise RuntimeError(f"古い形のデータベースです。{path} を消して(または別の場所にして)、作り直してください")
        if "environment_id" not in {row[1] for row in connection.execute("PRAGMA table_info(sessions)")}:      # 環境を足す前のデータベース
            connection.execute("ALTER TABLE sessions ADD COLUMN environment_id INTEGER")
        _initialized.add(str(path))

    # 3. 成功なら保存、失敗なら取り消して、閉じる
    try:
        yield connection
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    finally:
        connection.close()

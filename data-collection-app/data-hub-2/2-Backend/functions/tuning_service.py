"""環境の閾値を決める: 閾値決めの寿司打(専用の記録)→ 生データを閾値を変えて数え直し、答えの打鍵数に一番合う閾値を探す → 環境で使う

  閾値決めの寿司打: 環境の画面から始める。静止5秒だけ測り(タイピングの準備はしない)、寿司打を1ゲームして、
                    寿司打に出た「正しく打ったキーの数」と「ミスタイプ数」を答える。研究用のデータとは別の ml/data/_tuning/env-<環境の番号>/ に置く。
  閾値を探す      : 直近 GAMES_MAX 回の閾値決めの寿司打を、collect.py tune で数え直す(計測と同じ数え方。numpy の入った python3 で動かす)。
  使う            : 探した閾値を、その環境で使うと決めると、以降その環境を選んだ計測は、静止5秒だけで始まり、その閾値で数える。
閾値決めの作業は、内部のフォーム(保存先 _tuning)の作業として持つ(スタート・計測中・作業終わり・答えの流れは、普段の作業と同じ)。
"""
import json
import sqlite3
import subprocess

from functions import backend_settings, collector, environment_service, form_service, session_service
from functions.database import now_text
from functions.errors import Conflict, Invalid

TUNING_FORM_NAME = "閾値決め(寿司打)"
GAMES_MAX = 5                       # 閾値を探すのに使う、直近の閾値決めの寿司打の回数
TUNE_TIMEOUT_SEC = 600
COUNT_UNIT = "回"
FEATURES = [                        # 寿司打の共有フォーム(forms/sushida-version1.json)と同じ定義(同じ名前の特徴量を使い回せるように)
    {"name": "正しく打ったキーの数", "description": "寿司打のリザルト画面に出る", "kind": "number", "unit": "回"},
    {"name": "ミスタイプ数", "description": "寿司打のリザルト画面に出る", "kind": "number", "unit": "回"},
]


def collect_name(environment_id: int) -> str:
    return f"env-{environment_id}"


def tuning_form_id(conn: sqlite3.Connection) -> int:
    """閾値決めの内部のフォーム(無ければ作る。特徴量は、同じ名前があれば使い回す)"""
    row = conn.execute("SELECT id FROM forms WHERE data_folder = ?", (form_service.TUNING_FOLDER,)).fetchone()
    if row is not None:
        return row["id"]
    now, ids = now_text(), []
    for feature in FEATURES:
        found = conn.execute("SELECT id, kind, unit FROM features WHERE name = ?", (feature["name"],)).fetchone()
        if found is not None:
            if found["kind"] != "number" or found["unit"] != feature["unit"]:
                raise Conflict(f"特徴量「{feature['name']}」が、数値(単位 {feature['unit']})ではありません。閾値決めに使えないので、名前を変えてください")
            ids.append(found["id"])
        else:
            ids.append(conn.execute("INSERT INTO features (name, description, kind, options, min_value, max_value, unit, created_at, updated_at)"
                                    " VALUES (?, ?, 'number', '[]', 0, NULL, ?, ?, ?)",
                                    (feature["name"], feature["description"], feature["unit"], now, now)).lastrowid)
    name = TUNING_FORM_NAME
    if conn.execute("SELECT 1 FROM forms WHERE name = ?", (name,)).fetchone():
        name = f"{TUNING_FORM_NAME}(内部)"
    form_id = conn.execute("INSERT INTO forms (name, data_folder, created_at, updated_at) VALUES (?, ?, ?, ?)",
                           (name, form_service.TUNING_FOLDER, now, now)).lastrowid
    conn.executemany("INSERT INTO form_features (form_id, feature_id, phase, position) VALUES (?, ?, 'after', ?)",
                     [(form_id, feature_id, position) for position, feature_id in enumerate(ids)])
    return form_id


def start_tuning_session(conn: sqlite3.Connection, environment_id: int) -> dict:
    """閾値決めの寿司打を始める(静止5秒だけ測る)"""
    session_service.check_can_start(conn, environment_id)
    form = form_service.get_form(conn, tuning_form_id(conn))
    session_id = conn.execute(
        "INSERT INTO sessions (form_id, form_name, collect_name, environment_id, status, collect_enabled, features_json, before_values_json, started_at)"
        " VALUES (?, ?, ?, ?, 'measuring', ?, ?, '[]', ?)",
        (form["id"], form["name"], collect_name(environment_id), environment_id, int(collector.enabled()),
         json.dumps({"before": [], "after": form["after_features"]}, ensure_ascii=False), now_text())).lastrowid
    collector.start(session_id, collect_name(environment_id), backend_settings.ML_DATA_DIR / form_service.TUNING_FOLDER, environment_id, tuning=True)
    return session_service.get_session(conn, session_id)


def _answer(values: list) -> int:
    return int(sum(value["value"] for value in values if value.get("kind") == "number" and value.get("unit") == COUNT_UNIT
                   and isinstance(value.get("value"), (int, float))))


def list_games(conn: sqlite3.Connection, environment_id: int, limit: int = 20) -> list:
    """閾値決めの寿司打の記録(新しい順)。answer = 正しく打ったキーの数 + ミスタイプ数"""
    rows = conn.execute(
        "SELECT s.* FROM sessions s JOIN forms f ON f.id = s.form_id WHERE f.data_folder = ? AND s.environment_id = ? AND s.status = 'done'"
        " ORDER BY s.id DESC LIMIT ?", (form_service.TUNING_FOLDER, environment_id, limit)).fetchall()
    return [{"session_id": row["id"], "started_at": row["started_at"], "ended_at": row["ended_at"], "answer": _answer(json.loads(row["values_json"]))}
            for row in rows]


def state(conn: sqlite3.Connection, environment_id: int) -> dict:
    """環境の閾値の画面に出すもの: 閾値決めの寿司打の記録・使っている閾値・直近に探した結果"""
    environment_service.get_environment(conn, environment_id)              # 無ければ NotFound
    return {"games": list_games(conn, environment_id), "games_max": GAMES_MAX,
            "applied": environment_service.threshold_summary(environment_service.applied_threshold(conn, environment_id)),
            "latest": environment_service.threshold_summary(environment_service.latest_threshold(conn, environment_id))}


def search(conn: sqlite3.Connection, environment_id: int) -> dict:
    """直近 GAMES_MAX 回の閾値決めの寿司打から、閾値を探して残す(使うかは、apply で決める)"""
    environment_service.get_environment(conn, environment_id)
    games = [game for game in list_games(conn, environment_id, GAMES_MAX) if game["answer"] > 0]
    if not games:
        raise Invalid("閾値決めの寿司打の記録がありません。先に「閾値決めの寿司打を始める」から、1ゲーム以上してください")
    request = {"data_dir": str(backend_settings.ML_DATA_DIR / form_service.TUNING_FOLDER), "name": collect_name(environment_id),
               "games": [{"id": game["session_id"], "started": game["started_at"], "ended": game["ended_at"], "answer": game["answer"]} for game in games]}
    path = backend_settings.COLLECT_DIR / "tune_request.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(request, ensure_ascii=False), encoding="utf-8")
    try:
        done = subprocess.run(collector.command("tune", "--input", str(path)), cwd=backend_settings.COLLECT_DIR, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=TUNE_TIMEOUT_SEC)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise Conflict(f"閾値を探せませんでした: {error}")
    try:
        result = json.loads(done.stdout.strip().splitlines()[-1])
    except (IndexError, ValueError):
        raise Conflict(f"閾値を探せませんでした(collect.py tune の出力が読めません): {(done.stderr or done.stdout).strip()[-300:]}")
    if not result.get("ok"):
        raise Conflict(f"閾値を探せませんでした: {result.get('reason')}")
    saved = environment_service.save_threshold(conn, environment_id, result)
    return environment_service.threshold_summary(saved)

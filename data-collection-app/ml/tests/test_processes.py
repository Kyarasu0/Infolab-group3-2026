"""processes/(選定 → 学習 → 予測の判定、オーケストレーター)と、それを支える変更のテスト"""
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest
from fastapi.testclient import TestClient

from experiments.recorder import record_reader
from experiments.recorder.data_splitter import split_data
from functions import app_state, backend_settings, data_store, prediction_service, process_loader, training_service
from models.clustering.clustering_model import ClusteringModel
from scenarios.scenario_loader import load_scenario
from scenarios.scenario_runner import ScenarioRunner
from scenarios.training_data import TrainingData

KEYS = ["n_events", "speed", "speed_cv", "strength_median_g", "strength_cv",
        "interrupt_rate_per_min", "activity_ratio", "centroid_median_hz", "coverage"]
JST = timezone(timedelta(hours=9))
BASE_MS = 1_700_000_000_000
WINDOW_MS = 300_000


@pytest.fixture
def env(tmp_path, monkeypatch):
    """一時の場所に、データ・学習データ・成果物・記録を置く"""
    monkeypatch.setattr(backend_settings, "DATA_DB_PATH", tmp_path / "ml.db")
    monkeypatch.setattr(backend_settings, "TRAINING_DATA_PATH", tmp_path / "training_data.npz")
    monkeypatch.setattr(backend_settings, "ARTIFACTS_DIR", tmp_path / "artifacts")
    for module in (training_service, prediction_service):
        monkeypatch.setattr(module, "ARTIFACTS_DIR", tmp_path / "artifacts", raising=False)
    monkeypatch.setattr(training_service, "TRAINING_DATA_PATH", tmp_path / "training_data.npz")
    monkeypatch.setattr(prediction_service, "_runners", {})
    monkeypatch.setattr(record_reader, "RECORDS_DIR", tmp_path / "records")
    app_state.mode_state.change("train")
    process_loader.reset_orchestrator()
    # 学習を速くするため、AE のエポック数を減らした設定にする
    selection_layer = process_loader.load_process("01_selection_layer")
    original = selection_layer.load_settings()
    fast = {**original, "answers_as_svm_input": True, "scenario_overrides": {"autoencoder": {"epochs": 20}}}
    monkeypatch.setattr(selection_layer, "load_settings", lambda: fast)
    yield fast
    process_loader.reset_orchestrator()


def _iso(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, tz=JST).isoformat()


def _add_session(session_id, start_score, end_score, windows=20, user="kawano", shift=0.0, ended=True, breaks=(), seed=0):
    """1つの作業(連続作業1つ)を、窓と答えつきで入れる。shift は、最後の2割の窓のずれ"""
    rng = np.random.default_rng(seed + session_id)
    t0 = BASE_MS + session_id * 20 * 3_600_000
    rows = []
    for i in range(windows):
        values = rng.normal(0, 1, len(KEYS))
        if shift and i >= int(windows * 0.8):
            values[:5] += shift
        values[0] = 100 + 10 * values[0]   # n_events: 打鍵数らしい値にする(min_events 以上)
        rows.append({"window_start": _iso(t0 + i * WINDOW_MS), "window_end": _iso(t0 + (i + 1) * WINDOW_MS), **dict(zip(KEYS, values.tolist()))})
    data_store.save_windows(user, rows)
    answers = [{"phase": "start", "answered_at_ms": t0 - 1000, "fatigue": start_score[0], "stress": start_score[1]}]
    for k, (fatigue, stress) in enumerate(breaks):
        answers.append({"phase": "break", "answered_at_ms": t0 + (k + 1) * 1000 * 60, "fatigue": fatigue, "stress": stress})
    answers.append({"phase": "end", "answered_at_ms": t0 + windows * WINDOW_MS + 1000, "fatigue": end_score[0], "stress": end_score[1]})
    data_store.save_session({"id": session_id, "user_id": user, "status": "ended" if ended else "active", "answers": answers})


def _fill(user="kawano"):
    """低→低 3、低→高(疲労)3、低→高(ストレス)3、高→高(両方)1 の、10作業"""
    session = 0
    for _ in range(3):
        session += 1; _add_session(session, (1, 1), (2, 1), user=user)
    for _ in range(3):
        session += 1; _add_session(session, (1, 1), (5, 2), shift=5.0, user=user)
    for _ in range(3):
        session += 1; _add_session(session, (1, 1), (2, 5), shift=-5.0, user=user)
    session += 1; _add_session(session, (4, 4), (5, 5), shift=8.0, user=user)


def _layer(name):
    return process_loader.load_process(name)


# ---------------- 01 選定レイヤー ----------------
def test_選定は_低低_低高_高高で窓を振り分ける(env):
    _fill()
    selection = _layer("01_selection_layer").select("kawano")
    assert selection.ready
    works = selection.report["continuous_works"]
    assert (works["low_to_low"], works["low_to_high"], works["high_to_high"]) == (3, 6, 1)
    # 通常: 低低 3×20 + 低高 6×16(最初の8割)、異常: 低高 6×4 を疲労・ストレスに、高高 20 を「両方」に
    assert selection.report["windows"]["normal"] == 3 * 20 + 6 * 16
    assert selection.report["windows"]["abnormal"] == {"both": 20, "fatigue": 12, "stress": 12}
    data = selection.data
    assert data.feature_dim == len(KEYS) and data.normal_x.shape[1] == len(KEYS) + 2    # 問題データ + 答え(終了時の疲労・ストレス)
    assert len(data.normal_groups) == len(data.normal_x) and len(set(data.labeled_groups.tolist())) == 7


def test_答えを入力にしない設定なら_列は問題データだけ(env):
    _fill()
    settings = {**env, "answers_as_svm_input": False}
    data = _layer("01_selection_layer").select("kawano", settings).data
    assert data.feature_dim is None and data.normal_x.shape[1] == len(KEYS)


def test_回復した連続作業は使わず_休憩の押し直しは1つにまとめる(env):
    _fill()
    _add_session(20, (4, 4), (1, 1))                                      # 高 → 低: 使わない
    _add_session(21, (1, 1), (5, 5), shift=5.0, breaks=[(2, 2), (3, 3)])  # 休憩の答えを、1分以内に2回(押し直し)
    layer = _layer("01_selection_layer")
    works = layer.select("kawano").report["continuous_works"]
    assert works["recovery_excluded"] == 1
    assert layer.continuous_works("kawano", env)[-1]["session_id"] == 21


def test_通常だけでも_できる部品として選ばれる(env):
    for session in range(1, 4):
        _add_session(session, (1, 1), (2, 1))                             # 通常だけ
    selection = _layer("01_selection_layer").select("kawano")
    assert selection.ready and selection.report["parts"]["autoencoder"] and not selection.report["parts"]["svm"]
    assert len(selection.data.labeled_x) == 0 and selection.data.normal_x.shape == (60, len(KEYS) + 2)


def test_窓が少なすぎる状態は使わず_何も学習できなければ理由を返す(env):
    _add_session(1, (1, 1), (5, 2), windows=5, shift=5.0)                  # 通常4窓・異常1窓(どちらも足りない)
    selection = _layer("01_selection_layer").select("kawano")
    assert not selection.ready and "材料" in selection.reason and selection.report["parts"]["dropped_labels"] == {"fatigue": 1}


# ---------------- 03 予測レイヤー ----------------
def test_予測の判定は_数と_答えを入力にしていないことを見る(env):
    report = {"windows": {"normal": 100, "abnormal": {"fatigue": 20, "stress": 20}}, "answers_as_svm_input": False}
    judge = _layer("03_prediction_layer").judge
    assert judge(report, True, env)["can_predict"] is True
    assert judge({**report, "windows": {"normal": 10, "abnormal": {"fatigue": 5}}}, True, env)["can_predict"] is False
    answers_input = judge({**report, "answers_as_svm_input": True}, True, env)
    assert answers_input["can_predict"] is False and not answers_input["checks"][3]["ok"]


# ---------------- 00 オーケストレーター ----------------
def test_作業終了を見つけたら_選定_学習_予測の判定まで動き_同じ作業では動かない(env):
    _fill()
    orchestrator = process_loader.get_orchestrator()
    run = orchestrator.tick()
    assert run["status"] == "learned" and run["user_id"] == "kawano"
    cv = run["learning"]["cross_validation"]
    assert cv["status"] == "recorded" and cv["k"] == 5                    # 作業(グループ)が7つあるので、k=5
    assert run["learning"]["training"]["scenario"] == "01-decoded-to-svm"
    assert (backend_settings.ARTIFACTS_DIR / "01-decoded-to-svm" / "scenario.json").exists()
    assert backend_settings.TRAINING_DATA_PATH.exists()
    assert run["prediction"]["can_predict"] is True                       # シナリオは答えを入力にしておらず、窓の数も足りている
    assert orchestrator.tick() is None                                    # 学習済みの作業では、もう動かない
    # force なら、もう一度動く(同じ条件の評価は、記録があるので、やり直さない)
    again = orchestrator.tick(force=True)
    assert again["status"] == "learned" and again["learning"]["cross_validation"]["status"] == "exists"


def test_学習できる材料がないときは_理由を記録して_学習済みにする(env):
    _add_session(1, (1, 1), (2, 1), windows=3)
    orchestrator = process_loader.get_orchestrator()
    run = orchestrator.tick()
    assert run["status"] == "not_ready" and orchestrator.tick() is None


def test_通常だけでも_AEだけは学習される(env):
    for session in range(1, 4):
        _add_session(session, (1, 1), (2, 1))
    run = process_loader.get_orchestrator().tick()
    assert run["status"] == "learned" and run["learning"]["partial"] and run["learning"]["trained"] == ["autoencoder"]
    assert (backend_settings.ARTIFACTS_DIR / "partial" / "autoencoder").exists()
    assert not (backend_settings.ARTIFACTS_DIR / "01-decoded-to-svm").exists()
    assert run["prediction"]["can_predict"] is False                      # 部分的な学習では、予測に切り替えられない


def test_異常だけでも_SVMとクラスタリングは学習される(env):
    for session in range(1, 4):
        _add_session(session, (4, 4), (5, 2), shift=5.0)                  # 高→高(疲労)
    for session in range(4, 7):
        _add_session(session, (4, 4), (2, 5), shift=-5.0)                 # 高→高(ストレス)
    run = process_loader.get_orchestrator().tick()
    assert run["status"] == "learned" and run["learning"]["partial"]
    assert run["learning"]["trained"] == ["svm", "clustering:fatigue", "clustering:stress"]
    assert "autoencoder" in run["learning"]["skipped"]
    assert (backend_settings.ARTIFACTS_DIR / "partial" / "svm.joblib").exists()


def test_異常が1種類だけなら_AEとクラスタリングだけ学習する(env):
    for session in range(1, 4):
        _add_session(session, (1, 1), (2, 1))
    for session in range(4, 7):
        _add_session(session, (1, 1), (5, 2), shift=5.0)
    run = process_loader.get_orchestrator().tick()
    assert run["learning"]["trained"] == ["autoencoder", "clustering:fatigue"] and "svm" in run["learning"]["skipped"]


def test_評価できなくても_学習は行われる(env, monkeypatch):
    _fill()
    from experiments.recorder import experiment_recorder

    def broken(*args, **kwargs):
        raise ValueError("作業の数が足りない")
    monkeypatch.setattr(process_loader.load_process("02_learning_layer"), "execute_experiment", broken)
    run = process_loader.get_orchestrator().tick()
    assert run["status"] == "learned" and run["learning"]["cross_validation"]["status"] == "skipped"
    assert (backend_settings.ARTIFACTS_DIR / "01-decoded-to-svm" / "scenario.json").exists()


def test_両方そろえば_部品だけの古い結果は消える(env):
    for session in range(1, 4):
        _add_session(session, (1, 1), (2, 1))
    orchestrator = process_loader.get_orchestrator()
    orchestrator.tick()                                                   # 通常だけ → AE だけ
    assert (backend_settings.ARTIFACTS_DIR / "partial").exists()
    for session in range(4, 7):
        _add_session(session, (1, 1), (5, 2), shift=5.0)
    for session in range(7, 10):
        _add_session(session, (1, 1), (2, 5), shift=-5.0)
    assert orchestrator.tick()["learning"].get("partial") is None         # 両方そろった → シナリオの学習
    assert not (backend_settings.ARTIFACTS_DIR / "partial").exists()


def test_予測モードのあいだは学習しない(env):
    _fill()
    app_state.mode_state.change("predict")
    assert process_loader.get_orchestrator().tick() is None
    app_state.mode_state.change("train")


def test_終了していない作業では学習を始めない(env):
    _add_session(1, (1, 1), (5, 5), shift=5.0, ended=False)
    assert process_loader.get_orchestrator().tick() is None


def test_全体用は_全員の異常な窓を状態ごとにまとめてクラスタリングする(env):
    _fill("a")
    for session in range(11, 21):
        _add_session(session, (1, 1), (5, 2) if session % 2 else (2, 5), shift=5.0 if session % 2 else -5.0, user="b")
    orchestrator = process_loader.load_process("00_orchestrator").Orchestrator(role="global")
    run = orchestrator.tick()
    clusters = run["learning"]["clusters"]
    assert set(clusters) == {"both", "fatigue", "stress"}
    assert all(sum(info["cluster_sizes"]) == info["windows"] and info["method"] == "ward" for info in clusters.values())
    assert (backend_settings.ARTIFACTS_DIR / "global" / "clustering" / "fatigue.joblib").exists()


def test_APIで状態を見て_今すぐ1回動かせる(env):
    import server
    client = TestClient(server.app)
    _fill()
    assert client.get("/api/process/status").json()["runs"] == []
    body = client.post("/api/process/run", json={}).json()
    assert body["ran"] is True and body["result"]["status"] == "learned"
    assert client.post("/api/process/run", json={}).json() == {"ran": False, "result": None}
    assert client.get("/api/process/status").json()["runs"][0]["status"] == "learned"


# ---------------- 支える変更 ----------------
def test_作業のグループを同じfoldに入れて分ける(env):
    _fill()
    data = _layer("01_selection_layer").select("kawano").data
    plan = {"method": "kfold", "k": 5, "stratified": True, "seed": 0}
    for train, test in split_data(data, plan):
        assert not set(train.normal_groups.tolist()) & set(test.normal_groups.tolist())
        assert not set(train.labeled_groups.tolist()) & set(test.labeled_groups.tolist())
    with pytest.raises(ValueError, match="作業"):
        list(split_data(data, {**plan, "k": 20}))


def test_学習データを保存して読み直せる_グループも答えの列数も残る(env, tmp_path):
    _fill()
    data = _layer("01_selection_layer").select("kawano").data
    data.to_npz(tmp_path / "d.npz")
    loaded = TrainingData.from_npz(tmp_path / "d.npz")
    assert loaded.feature_dim == data.feature_dim and (loaded.labeled_groups == data.labeled_groups).all()
    sub = loaded.subset(np.arange(5), np.arange(3))
    assert len(sub.normal_groups) == 5 and len(sub.labeled_groups) == 3


def test_答えも入力にしたモデルは_答えなしでは予測できない(env):
    _fill()
    data = _layer("01_selection_layer").select("kawano").data
    scenario = load_scenario("01-decoded-to-svm")
    scenario["parameters"] = {"autoencoder": {"epochs": 20}}
    runner = ScenarioRunner(scenario)
    runner.fit(data)
    assert runner.feature_dim == len(KEYS) and len(runner.predict(data.labeled_x[:3])) == 3
    with pytest.raises(ValueError, match="答え"):
        runner.predict(data.labeled_x[:3, : len(KEYS)])


def test_ウォード法は_新しいデータを一番近い中心に割り当てる():
    rng = np.random.default_rng(0)
    x = np.vstack([rng.normal(0, 0.3, (30, 3)), rng.normal(6, 0.3, (30, 3))])
    model = ClusteringModel({"method": "ward", "n_clusters": 2, "seed": 0})
    model.fit(x)
    assert len(set(model.predict(x[:30]))) == 1 and model.predict([[0, 0, 0]]) != model.predict([[6, 6, 6]])
    assert model.describe()["cluster_count"] == 2


def test_文字列で届いた数値の窓も_選定で使える(env):
    """collect.py の windows.csv の値は、文字列("6.18")で届くことがある(空欄は "")"""
    _fill()
    stringified = []
    for window in data_store.list_windows("kawano"):
        window = {k: (str(v) if k in KEYS else v) for k, v in window.items() if k != "user_id"}
        stringified.append(window)
    data_store.save_windows("textual", stringified[:20])
    layer = _layer("01_selection_layer")
    assert layer._number("6.18") == 6.18 and layer._number("") is None and layer._number(None) is None and layer._number("abc") is None
    works = layer.continuous_works(None, env)
    assert any(w["windows"] for w in works)
    assert layer._features(stringified[0], KEYS) is not None


def test_空欄が少ない窓は中央値で埋めて使い_多い窓は使わない(env):
    """collect.py は、打鍵が少ない窓の speed_cv を空欄にする"""
    _fill()
    layer = _layer("01_selection_layer")
    base = layer.select("kawano", env)
    assert base.report["windows"]["imputed"] == 0
    # 窓の特徴量を、1つ空欄にしたデータ(全部の窓)でも、学習用に選べる
    import sqlite3, json
    with sqlite3.connect(backend_settings.DATA_DB_PATH) as db:
        for row_id, values in db.execute("SELECT rowid, values_json FROM windows").fetchall():
            d = json.loads(values)
            d["speed_cv"] = ""
            db.execute("UPDATE windows SET values_json = ? WHERE rowid = ?", (json.dumps(d), row_id))
    imputed = layer.select("kawano", env)
    assert imputed.ready and imputed.report["windows"]["imputed"] == imputed.report["windows"]["normal"] + sum(imputed.report["windows"]["abnormal"].values())
    assert imputed.report["feature_medians"]["speed_cv"] == 0.0              # 全部が空欄の特徴量は、0 で埋める
    # 空欄を許す数を0にすると、空欄のある窓は、全部使われない
    strict = layer.select("kawano", {**env, "max_missing_features": 0})
    assert not strict.ready and strict.report["windows"]["dropped_missing"] > 0


def test_打鍵がほとんどない窓は使わない(env):
    _fill()
    layer = _layer("01_selection_layer")
    base = layer.select("kawano", env)
    assert base.report["windows"]["dropped_idle"] == 0
    # 打鍵数の下限を、どの窓も満たさない値にすると、全部の窓が使われない
    idle = layer.select("kawano", {**env, "min_events": 10 ** 9})
    assert not idle.ready and idle.report["windows"]["dropped_idle"] > 0


# ---------------- シナリオの「データセット」(data/ の .db) ----------------
def _make_user_db(path, user, tmp_path, monkeypatch):
    """別の .db に、1人分(作業の番号は 1〜10。他の人と重なる)を作る"""
    monkeypatch.setattr(backend_settings, "DATA_DB_PATH", path)
    _fill(user)


def test_データセットにフォルダを指定すると_ユーザーごとの_dbをまとめて読む(env, tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    monkeypatch.setattr(backend_settings, "DATA_DIR", data_dir)
    for user in ("kawano", "hayashi"):
        _make_user_db(data_dir / "set1" / f"ml_{user}.db", user, tmp_path, monkeypatch)
    monkeypatch.setattr(backend_settings, "DATA_DB_PATH", tmp_path / "live.db")       # いつもの DB は、空
    layer = _layer("01_selection_layer")

    assert not layer.select().ready                                                   # データセットなし: 空の DB なので材料が無い
    both = layer.select(None, {**env, "dataset": "set1"})
    one_user = layer.select("hayashi", {**env, "dataset": "set1"})
    assert both.ready and one_user.ready
    assert len(both.data.normal_x) == 2 * len(one_user.data.normal_x)                 # 作業の番号が重なっても、2人分そろう
    assert len(set(both.data.normal_groups.tolist())) == 2 * len(set(one_user.data.normal_groups.tolist()))


def test_データセットに_dbファイルを指定できる_元のファイルは変えない(env, tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    monkeypatch.setattr(backend_settings, "DATA_DIR", data_dir)
    _make_user_db(data_dir / "ml_one.db", "kawano", tmp_path, monkeypatch)
    before = (data_dir / "ml_one.db").read_bytes()
    monkeypatch.setattr(backend_settings, "DATA_DB_PATH", tmp_path / "live.db")
    selection = _layer("01_selection_layer").select(None, {**env, "dataset": "ml_one.db"})
    assert selection.ready and (data_dir / "ml_one.db").read_bytes() == before


def test_データセットが無い_data_の外なら_分かるエラー(env, tmp_path, monkeypatch):
    monkeypatch.setattr(backend_settings, "DATA_DIR", tmp_path / "data")
    (tmp_path / "data").mkdir()
    layer = _layer("01_selection_layer")
    with pytest.raises(ValueError, match="見つかりません"):
        layer.select(None, {**env, "dataset": "nothing.db"})
    with pytest.raises(ValueError, match="の中を指定"):
        layer.select(None, {**env, "dataset": "../outside.db"})

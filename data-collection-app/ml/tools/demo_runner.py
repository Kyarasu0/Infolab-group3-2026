"""デモ用データ(複製・捏造)で、学習を動かし、画面に出す・消すための共通の部品

本物のDB(data/ml.db)・本物の実験の記録は、変えない。学習は、デモ用のDBで動かす。
--show-in-ui のときだけ、成果物(artifacts/)と学習データ(data/training_data.npz)を、学習の画面が読む場所に置く
(artifacts/DEMO.txt の印を付ける。消すのは clear_demo)。
"""
import json
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MARKER = ROOT / "artifacts" / "DEMO.txt"


def set_env(db_path: Path, show_in_ui: bool = False) -> None:
    """学習で使う、DB・記録・成果物の場所を、デモ用にする。functions を読み込む「前」に呼ぶ(読み込んだあとでは、反映されない)"""
    os.environ.update(ML_DATA_DB=str(db_path), ML_RECORDS_DIR=str(ROOT / "experiments" / "records-test"))
    if not show_in_ui:
        os.environ.update(ML_ARTIFACTS_DIR=str(ROOT / "artifacts-test"), ML_TRAINING_DATA=str(ROOT / "data" / "training_data_test.npz"))


def learn(db_path: Path, show_in_ui: bool, force: bool = True) -> dict:
    """デモ用のDBで、オーケストレーター(選定 → 学習 → 予測の判定)を1回動かして、その結果を返す"""
    set_env(db_path, show_in_ui)
    sys.path[:0] = [str(ROOT), str(ROOT / "2-Backend")]
    from functions import app_state, backend_settings, process_loader   # 環境変数のあとに読み込む
    if Path(backend_settings.DATA_DB_PATH).resolve() != Path(db_path).resolve():
        # すでに functions を読み込んでいて、本物のDBを使ってしまう。本物のデータに、触れないよう、ここで止める
        raise SystemExit(f"デモ用のDBが使われていません({backend_settings.DATA_DB_PATH})。set_env を、先に呼んでください")
    app_state.mode_state.change("train")
    run = process_loader.load_process("00_orchestrator").Orchestrator(role="personal").tick(force=force)
    if show_in_ui and run and run.get("status") == "learned":
        MARKER.parent.mkdir(exist_ok=True)
        MARKER.write_text("疑似データ(tools/)で作った、デモ用の成果物です。消すには --clear-demo\n", encoding="utf-8")
    return run


def selection_report(db_path: Path) -> dict:
    """デモ用のDBを、選定したときの報告(学習できる数か、を調べるため)。環境変数を、先に設定してから読み込む"""
    os.environ.update(ML_DATA_DB=str(db_path))
    sys.path[:0] = [str(ROOT), str(ROOT / "2-Backend")]
    from functions import process_loader
    layer = process_loader.load_process("01_selection_layer")
    return layer.select(None, layer.load_settings()).report


def clear_demo() -> str:
    """画面に出したデモを消す(artifacts/ と data/training_data.npz)。印が無ければ、何もしない"""
    if not MARKER.exists():
        return "画面に出したデモは、ありません(artifacts/DEMO.txt がありません)"
    shutil.rmtree(ROOT / "artifacts", ignore_errors=True)
    (ROOT / "data" / "training_data.npz").unlink(missing_ok=True)
    return "画面に出したデモを、消しました(artifacts/ と data/training_data.npz)"


def print_summary(run: dict) -> None:
    """学習の結果を、読みやすく表示する"""
    if not run:
        print("学習する作業が、見つかりませんでした")
        return
    print(f"状態: {run['status']} {run.get('reason', '')}  / {run.get('seconds')}秒")
    print("連続作業:", run["selection"]["continuous_works"])
    print("窓:", run["selection"]["windows"])
    print("学習できる部品:", run["selection"]["parts"])
    if run.get("learning"):
        cv = run["learning"].get("cross_validation") or {}
        print("交差検証:", cv.get("status"), "k =", cv.get("k"), cv.get("reason") or "",
              {k: round(v["mean"], 3) for k, v in (cv.get("summary") or {}).items() if v})
        training = run["learning"].get("training")
        if training:
            print("全データで学習:", {k: (round(v, 3) if isinstance(v, float) else v) for k, v in training["metrics"].items()})
        else:
            print("学習(部品だけ):", run["learning"].get("trained"))
    print("予測の判定:", "切り替えられる" if run.get("prediction", {}).get("can_predict") else "切り替えられない",
          [c["name"] for c in run.get("prediction", {}).get("checks", []) if not c["ok"]])

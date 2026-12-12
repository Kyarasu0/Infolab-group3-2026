"""02 学習レイヤー: シナリオに沿って入力を渡して学習し、評価して、重みを保存する

個人用(personal): 通常と異常の両方(AE と SVM)がそろえば、シナリオ(AE → SVM → クラスタリング)を学習する。
  片方しかないときは、できる部品だけを学習して、artifacts/partial/ に保存する(通常だけ: AE、異常だけ: SVM とクラスタリング)。
  1. 選定したデータを、学習データのファイルに保存する(画面の散布図などは、このファイルを使う)
  2. k分割交差検証で評価して、記録者(experiments)に記録する。同じ作業の窓は、同じ fold に入れる
     (同じ条件の記録が、すでにあれば、もう一度は評価しない。作業が足りないなど、評価できないときは、評価だけやめて、学習は続ける)
  3. 全データで学習して、重み・構成・結果を artifacts/ に保存する(画面の散布図・誤差の分布に出る)
全体用(global): 全員の異常な窓を、疲労・ストレス・両方ごとに、まとめてクラスタリングする(AE・SVM は使わない)
"""
import shutil
from pathlib import Path

import numpy as np
from sklearn.metrics import silhouette_score

from experiments.recorder import record_reader
from experiments.recorder.evaluation_plan import load_plan
from experiments.recorder.experiment_recorder import build_experiment, execute_experiment, data_settings_of
from experiments.recorder.run_key import make_run_key
from models.autoencoder.autoencoder import Autoencoder
from models.clustering.clustering_model import ClusteringModel
from models.common import load_json, save_json
from models.svm.svm_classifier import SvmClassifier
from scenarios.scenario_loader import load_scenario, merge_parameters
from functions import backend_settings, prediction_service, training_service


def learn_personal(selection, settings: dict, on_epoch=None) -> dict:
    """個人用: 両方そろえば、評価(k分割交差検証)と全データでの学習。片方だけなら、できる部品だけ学習する"""
    parts = selection.report["parts"]
    if not (parts["autoencoder"] and parts["svm"]):
        return _learn_parts(selection, settings, on_epoch)
    shutil.rmtree(backend_settings.ARTIFACTS_DIR / "partial", ignore_errors=True)       # 部品だけの古い結果は、もう要らない
    data, scenario = selection.data, settings["scenario"]
    path = backend_settings.TRAINING_DATA_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    data.to_npz(path)

    result = {"scenario": scenario, "cross_validation": _cross_validate(data, settings, path, on_epoch)}
    result["training"] = training_service.train_scenario(scenario, on_epoch, settings.get("scenario_overrides") or None)
    prediction_service.forget_runner(scenario)
    return result


def _cross_validate(data, settings: dict, path, on_epoch) -> dict:
    # 1. 作業の数がkに足りなければ、kを小さくする(2作業より少なければ、評価できない)
    plan = load_plan(settings["evaluation_plan"])
    groups = min(len(set(data.normal_groups.tolist())), len(set(data.labeled_groups.tolist())))
    k = min(plan["k"], groups)
    if k < 2:
        return {"status": "skipped", "reason": f"作業が{groups}つしかないので、交差検証できません(2つ以上必要)"}

    # 2. 実験の条件と実行キーを作る(kを小さくしたときは、その計画で作る)
    experiment = build_experiment(settings["scenario"], settings["evaluation_plan"],
                                  settings.get("scenario_overrides") or None, path, data_settings=data_settings_of(settings))
    experiment["plan"] = {**plan, "k": k}
    scenario = experiment["scenario"]
    experiment["run_key"] = make_run_key(scenario["pipeline"], scenario["parameters"], experiment["plan"], experiment["data_hash"])

    # 3. 同じ条件の記録があれば、評価しない。なければ、評価して記録する(評価できなくても、学習は止めない)
    existing = record_reader.find_by_run_key(experiment["run_key"])
    if existing:
        return {"status": "exists", "k": k, "record_id": existing["id"], "summary": existing["summary"]}
    try:
        record = execute_experiment(experiment, data, note="自動(作業終了)", on_epoch=on_epoch)
    except ValueError as error:
        return {"status": "skipped", "reason": f"評価できませんでした: {error}"}
    return {"status": "recorded", "k": k, "record_id": record["id"], "summary": record["summary"]}


def _learn_parts(selection, settings: dict, on_epoch=None) -> dict:
    """通常だけ・異常だけのとき: 材料がある部品だけを、別々に学習して、artifacts/partial/ に保存する"""
    data, parts = selection.data, selection.report["parts"]
    out_dir = backend_settings.ARTIFACTS_DIR / "partial"
    scenario = load_scenario(settings["scenario"])
    if settings.get("scenario_overrides"):
        from experiments.recorder.experiment_recorder import apply_overrides
        scenario = apply_overrides(scenario, settings["scenario_overrides"])
    parameters = merge_parameters(scenario)
    result = {"partial": True, "trained": [], "skipped": {}}

    if parts["autoencoder"]:
        feature_columns = data.feature_dim or data.normal_x.shape[1]
        autoencoder = Autoencoder(parameters["autoencoder"])
        autoencoder.fit(data.normal_x[:, :feature_columns], on_epoch)
        autoencoder.save(out_dir / "autoencoder")
        result["trained"].append("autoencoder")
        result["autoencoder"] = {"normal_windows": int(len(data.normal_x)), "anomaly_threshold": float(autoencoder.anomaly_threshold)}
    else:
        result["skipped"]["autoencoder"] = "通常の窓が足りません"
    if parts["svm"]:
        svm = SvmClassifier(parameters["svm"])
        svm.fit(data.labeled_x, data.labels)
        svm.save(out_dir / "svm.npz")
        result["trained"].append("svm")
    else:
        result["skipped"]["svm"] = "異常が2種類以上そろっていません"
    for label in parts["clustering"]:
        model = ClusteringModel(parameters["clustering"])
        model.fit(data.labeled_x[data.labels == label])
        model.save(out_dir / "clustering" / f"{label}.npz")
        result["trained"].append(f"clustering:{label}")
    save_json(result, out_dir / "result.json")
    return result


def learn_global(selection, settings: dict) -> dict:
    """全体用: 異常な窓を、状態ごとにクラスタリングして、中心を保存する(使うのは、窓が足りている状態だけ)"""
    data = selection.data
    out_dir = backend_settings.ARTIFACTS_DIR / "global"
    clusters = {}
    for label in sorted(set(data.labels.tolist())):
        x = data.labeled_x[data.labels == label]
        model = ClusteringModel(load_json(Path(__file__).resolve().parents[1] / "models" / "clustering" / "clustering.json"))
        model.fit(x)
        assigned = np.array(model.predict(x))
        silhouette = float(silhouette_score(x, assigned)) if len(set(assigned.tolist())) >= 2 and len(x) > len(set(assigned.tolist())) else None
        model.save(out_dir / "clustering" / f"{label}.npz")
        clusters[label] = {"windows": int(len(x)), "cluster_sizes": [int((assigned == c).sum()) for c in sorted(set(assigned.tolist()))],
                           "silhouette": silhouette, "method": model.params["method"]}
    save_json({"clusters": clusters}, out_dir / "result.json")
    return {"clusters": clusters}

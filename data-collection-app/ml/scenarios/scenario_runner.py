"""シナリオの順番どおりにモデルをつなぎ、学習・予測・評価を行う"""
from pathlib import Path

import numpy as np

from models.autoencoder.autoencoder import Autoencoder
from models.clustering.clustering_model import ClusteringModel
from models.dagmm.dagmm import Dagmm
from models.common import as_2d_array, load_json, save_json
from models.svm.svm_classifier import SvmClassifier
from scenarios.evaluation_metrics import compute_metrics
from scenarios.feature_sets import build_feature_sets
from scenarios.scenario_loader import merge_parameters, validate_scenario
from scenarios.training_data import TrainingData

NORMAL_STATE = "normal"
ABNORMAL_STATE = "abnormal"       # SVM が無いシナリオ(AE だけ)は、乖離を見つけたら、状態の名前の代わりに、これを返す
DEFAULT_MAX_MISSING_FEATURES = 3   # 予測のとき、1サンプルで埋めてよい欠損の数(学習側の max_missing_features と同じ)


class ScenarioRunner:
    def __init__(self, scenario: dict):
        # 1. シナリオを検証し、モデルごとのパラメータを合成する
        validate_scenario(scenario)
        self.scenario = scenario
        self.parameters = merge_parameters(scenario)
        self.autoencoder = None
        self.dagmm = None       # 教師なしの異常検知(AE が無いとき、乖離ゲートと乖離スコアに使う)
        self.svm = None
        self.clusterings = {}   # 状態ラベルごとのクラスタリング
        self.input_dim = None   # 学習時の入力の列数(問題データ+答え。予測時の検査に使う)
        self.feature_dim = None  # そのうち、先頭の「問題データ」の列数(残りは答えのスコア。AE は問題データだけを見る)
        self.column_medians = None   # 学習データの列ごとの中央値(予測時の欠損を埋める。古いモデルには無い)
        self.max_missing_features = DEFAULT_MAX_MISSING_FEATURES

    def fit(self, data: TrainingData, on_epoch=None) -> dict:
        # 1. 入力次元をそろえて記録する(通常データとラベル付きデータで同じ次元)
        if data.normal_x.shape[1] != data.labeled_x.shape[1]:
            raise ValueError("通常データとラベル付きデータで、特徴量の数が違います")
        self.input_dim = int(data.labeled_x.shape[1])
        self.feature_dim = int(data.feature_dim) if data.feature_dim else self.input_dim
        self.column_medians = np.median(np.vstack([data.normal_x, data.labeled_x]), axis=0).tolist()

        # 2. パイプラインの順に、各モデルを学習する
        for stage in self.scenario["pipeline"]:
            model = stage["model"]
            features = self.feature_sets(data.labeled_x)

            if model == "autoencoder":
                self.autoencoder = Autoencoder(self.parameters["autoencoder"])
                self.autoencoder.fit(self.autoencoder_input(data.normal_x), on_epoch)
            elif model == "dagmm":
                self.dagmm = Dagmm(self.parameters["dagmm"])
                self.dagmm.fit(self.autoencoder_input(data.normal_x), on_epoch)
            elif model == "svm":
                self.svm = SvmClassifier(self.parameters["svm"])
                self.svm.fit(features[stage.get("input", "raw")], data.labels)
            elif model == "clustering":
                self._fit_clusterings(features[stage.get("input", "raw")], data.labels)

        # 3. 学習曲線を、画面表示用に返す
        detector = self.detector
        loss_history = detector.loss_history if detector else []
        return {"autoencoder_loss": loss_history}

    def predict(self, x) -> list:
        # 1. 欠損(null)を学習時の中央値で埋め、学習時と同じ入力次元か確認する
        x = self._fill_missing(as_2d_array(x, allow_missing=True))
        if self.input_dim is not None and x.shape[1] != self.input_dim:
            if self.feature_dim and x.shape[1] == self.feature_dim:
                raise ValueError("このモデルは、答え(labels)の疲労・ストレスのスコアも入力にします。"
                                 f"問題データの後ろに、答えの列を足してください(学習時の列数: {self.input_dim})")
            raise ValueError(
                f"入力の特徴量数が学習時と違います(学習時: {self.input_dim}、今回: {x.shape[1]})"
            )

        # 2. 特徴量を作り、乖離スコアで「通常」を先に除く(ゲート)
        features = self.feature_sets(x)
        row_count = len(features["raw"])
        ae_x = self.autoencoder_input(x)
        detector = self.detector
        scores = None if detector is None else (
            detector.reconstruction_error(ae_x) if detector is self.autoencoder else detector.anomaly_scores(ae_x))
        use_gate = detector is not None and self.scenario.get("anomaly_gate", True)
        active = detector.is_anomalous(ae_x) if use_gate else np.ones(row_count, bool)

        # 3. 乖離のあるサンプルだけ、SVMで状態を判定する(SVM が無いシナリオは、「異常」とだけ判定する)
        states = [NORMAL_STATE] * row_count
        probabilities = [None] * row_count
        svm_features = features[self.input_of("svm")]
        if self.svm is None:
            states = [ABNORMAL_STATE if flag else NORMAL_STATE for flag in active]
        elif active.any():
            active_features = svm_features[active]
            for row, state, probability in zip(
                np.flatnonzero(active),
                self.svm.predict(active_features),
                self.svm.predict_proba(active_features),
            ):
                states[row] = state
                probabilities[row] = probability

        # 4. 状態ごとのクラスタリングで、サブタイプを決める
        subtypes = self._predict_subtypes(features[self.input_of("clustering")], states)

        return [
            {
                "state": states[row],
                "subtype": subtypes[row],
                "anomaly_score": None if scores is None else float(scores[row]),
                "state_probabilities": probabilities[row],
            }
            for row in range(row_count)
        ]

    def evaluate(self, test_data: TrainingData) -> dict:
        # 1. 評価データと通常データに予測を行う
        predictions = self.predict(test_data.labeled_x)
        normal_predictions = self.predict(test_data.normal_x)

        # 2. 状態ごとに、サブタイプの分かれ具合を測る材料を集める
        features = self.feature_sets(test_data.labeled_x)
        cluster_features = features[self.input_of("clustering")]
        cluster_materials = {}
        for label, model in self.clusterings.items():
            rows = test_data.labels == label
            if rows.sum() >= 3:
                cluster_materials[label] = (
                    cluster_features[rows], model.predict(cluster_features[rows])
                )
        # SVM が無いシナリオは、状態を当てないので、異常はすべて「異常」として数える(正解率 = 異常を見つけた割合)
        labels = test_data.labels if self.svm is not None else np.array([ABNORMAL_STATE] * len(test_data.labels))
        return compute_metrics(predictions, labels, normal_predictions, cluster_materials)

    def evaluate_per_model(self, test_data: TrainingData) -> dict:
        """モデル単体の成功率(ほかのモデルの判定を通さずに、そのモデルだけで測る)

        detector(AE / DAGMM): 通常と異常を見分けられるか(異常を見つけた割合・通常の誤検出・ROC-AUC)
        svm: 異常な窓の、状態の正解率とF1(乖離ゲートを通さず、全部の異常な窓を判定させる)
        clustering: 状態ごとの、サブタイプの分かれ具合(シルエット係数)
        """
        from sklearn.metrics import accuracy_score, f1_score, roc_auc_score, silhouette_score
        result = {}
        abnormal, normal = test_data.labeled_x, test_data.normal_x
        detector = self.detector
        if detector is not None and len(abnormal) and len(normal):
            def scores(x):
                x = self.autoencoder_input(x)
                return detector.reconstruction_error(x) if detector is self.autoencoder else detector.anomaly_scores(x)
            abnormal_scores, normal_scores = scores(abnormal), scores(normal)
            result["detector"] = {
                "model": "autoencoder" if detector is self.autoencoder else "dagmm",
                "detection_rate": float(detector.is_anomalous(self.autoencoder_input(abnormal)).mean()),
                "false_alarm_rate": float(detector.is_anomalous(self.autoencoder_input(normal)).mean()),
                "accuracy": float((detector.is_anomalous(self.autoencoder_input(abnormal)).sum()
                                   + (~detector.is_anomalous(self.autoencoder_input(normal))).sum()) / (len(abnormal) + len(normal))),
                "balanced_accuracy": float((detector.is_anomalous(self.autoencoder_input(abnormal)).mean()
                                            + 1 - detector.is_anomalous(self.autoencoder_input(normal)).mean()) / 2),
                "roc_auc": float(roc_auc_score([0] * len(normal) + [1] * len(abnormal), np.concatenate([normal_scores, abnormal_scores]))),
                "n_abnormal": int(len(abnormal)), "n_normal": int(len(normal)),
            }
        if self.svm is not None and len(abnormal):
            predicted = self.svm.predict(self.feature_sets(abnormal)[self.input_of("svm")])
            result["svm"] = {"accuracy": float(accuracy_score(test_data.labels, predicted)),
                             "macro_f1": float(f1_score(test_data.labels, predicted, average="macro", zero_division=0)),
                             "n": int(len(abnormal))}
        if self.clusterings and len(abnormal):
            features = self.feature_sets(abnormal)[self.input_of("clustering")]
            per_state = {}
            for label, model in self.clusterings.items():
                rows = test_data.labels == label
                clusters = model.predict(features[rows]) if rows.any() else []
                silhouette = (float(silhouette_score(features[rows], clusters)) if 2 <= len(set(clusters)) < int(rows.sum()) else None)
                per_state[label] = {"silhouette": silhouette, "windows": int(rows.sum()), "clusters": int(model.describe()["cluster_count"])}
            result["clustering"] = {"per_state": per_state}
        return result

    def describe_architecture(self, include_values: bool = False) -> dict:
        """シナリオ全体の構成(各モデルの層・パラメータ量)を返す"""
        # 1. 学習済みのモデルだけ、構成を説明する
        architecture = {"scenario": self.scenario.get("name"), "pipeline": self.scenario["pipeline"],
                        "input_dim": self.input_dim, "feature_dim": self.feature_dim}
        if self.autoencoder:
            architecture["autoencoder"] = self.autoencoder.describe(include_values)
        if self.dagmm:
            architecture["dagmm"] = self.dagmm.describe(include_values)
        if self.svm:
            architecture["svm"] = self.svm.describe()
        architecture["clustering"] = {
            label: model.describe() for label, model in self.clusterings.items()
        }
        return architecture

    def save(self, directory) -> None:
        # 1. シナリオと、学習済みの各モデルを保存する
        directory = Path(directory)
        save_json(self.scenario, directory / "scenario.json")
        save_json({"input_dim": self.input_dim, "feature_dim": self.feature_dim,
                   "column_medians": self.column_medians, "max_missing_features": self.max_missing_features},
                  directory / "runner_meta.json")
        save_json(self.describe_architecture(), directory / "architecture.json")
        if self.autoencoder:
            self.autoencoder.save(directory / "autoencoder")
        if self.dagmm:
            self.dagmm.save(directory / "dagmm")
        if self.svm:
            self.svm.save(directory / "svm.npz")
        for label, model in self.clusterings.items():
            model.save(directory / "clustering" / f"{label}.npz")

    @classmethod
    def load(cls, directory) -> "ScenarioRunner":
        # 1. 保存したシナリオから、同じ構成を作ってモデルを読み込む
        directory = Path(directory)
        runner = cls(load_json(directory / "scenario.json"))
        meta = load_json(directory / "runner_meta.json")
        runner.input_dim = meta["input_dim"]
        runner.feature_dim = meta.get("feature_dim", meta["input_dim"])
        runner.column_medians = meta.get("column_medians")
        runner.max_missing_features = meta.get("max_missing_features", DEFAULT_MAX_MISSING_FEATURES)
        if (directory / "autoencoder").exists():
            runner.autoencoder = Autoencoder.load(directory / "autoencoder")
        if (directory / "dagmm").exists():
            runner.dagmm = Dagmm.load(directory / "dagmm")
        if (directory / "svm.npz").exists():
            runner.svm = SvmClassifier.load(directory / "svm.npz")
        for path in sorted((directory / "clustering").glob("*.npz")):
            runner.clusterings[path.stem] = ClusteringModel.load(path)
        return runner

    def _fill_missing(self, x: np.ndarray) -> np.ndarray:
        """欠損(NaN)を、学習時の列ごとの中央値で埋める。埋められないときは、エラーにする"""
        # 1. 欠損が無ければ、そのまま返す
        missing = np.isnan(x)
        if not missing.any():
            return x

        # 2. 次元の確認(次元が違うと、どの列の欠損か分からない)と、埋める材料の確認をする
        if self.input_dim is not None and x.shape[1] != self.input_dim:
            return x
        if self.column_medians is None:
            raise ValueError("このモデルには、欠損を埋める中央値が保存されていません。欠損のない入力を渡すか、再学習してください")

        # 3. 欠損が多すぎるサンプルは断り、残りを中央値で埋める
        if (missing.sum(axis=1) > self.max_missing_features).any():
            raise ValueError(f"欠損(null)が{self.max_missing_features}個を超えるサンプルがあります")
        return np.where(missing, np.asarray(self.column_medians), x)

    @property
    def detector(self):
        """乖離(異常)を測るモデル。AE があれば AE、なければ DAGMM、どちらも無ければ None"""
        return self.autoencoder or self.dagmm

    def prepare_input(self, x) -> np.ndarray:
        """予測と同じ前処理(欠損を学習時の中央値で埋める)をした入力を返す。別のモデルへ渡すときに使う"""
        return self._fill_missing(as_2d_array(x, allow_missing=True))

    def autoencoder_input(self, x):
        """AE が見る部分(先頭の「問題データ」の列だけ)"""
        x = as_2d_array(x)
        return x[:, : self.feature_dim] if self.feature_dim else x

    def feature_sets(self, x) -> dict:
        """後段のモデルに渡す特徴量。答えの列があれば、どの特徴量の後ろにも足す"""
        x = as_2d_array(x)
        sets = build_feature_sets(self.autoencoder_input(x), self.autoencoder)
        answers = x[:, self.feature_dim:] if self.feature_dim else x[:, :0]
        if answers.shape[1]:
            sets = {name: np.hstack([values, answers]) for name, values in sets.items()}
        return sets

    def input_of(self, model: str) -> str:
        for stage in self.scenario["pipeline"]:
            if stage["model"] == model:
                return stage.get("input", "raw")
        return "raw"

    def _fit_clusterings(self, features, labels) -> None:
        # 状態(stress / fatigue)ごとに、別々にクラスタリングする
        for label in sorted(set(labels)):
            model = ClusteringModel(self.parameters["clustering"])
            model.fit(features[labels == label])
            self.clusterings[str(label)] = model

    def _predict_subtypes(self, features, states: list) -> list:
        subtypes = [None] * len(states)
        for label, model in self.clusterings.items():
            rows = np.array([state == label for state in states])
            if rows.any():
                for row, subtype in zip(np.flatnonzero(rows), model.predict(features[rows])):
                    subtypes[row] = subtype
        return subtypes

"""学習・評価に使うデータのまとまり(次元数は問わない)"""
from dataclasses import dataclass
from typing import Optional

import numpy as np

from models.common import as_2d_array


@dataclass
class TrainingData:
    normal_x: np.ndarray    # 通常時のタイピング(オートエンコーダーの学習用)
    labeled_x: np.ndarray   # ラベル付きデータ(SVM・クラスタリングの学習用)
    labels: np.ndarray      # labeled_x の状態ラベル(例: "stress", "fatigue")
    # 以下は省略できる。省略すると、これまでと同じ動きになる
    feature_dim: Optional[int] = None         # 先頭のこの列数が「問題データ」、残りの列が「答え(labels のスコア)」
    normal_groups: Optional[np.ndarray] = None   # normal_x の各行が属する作業の番号(同じ作業を同じ fold に入れるため)
    labeled_groups: Optional[np.ndarray] = None  # labeled_x の各行が属する作業の番号

    @classmethod
    def from_npz(cls, npz_path) -> "TrainingData":
        # 1. npzから、3つの配列と、あれば、答えの列数・グループを読み込む
        with np.load(npz_path, allow_pickle=False) as saved:
            optional = lambda key: saved[key] if key in saved.files else None
            feature_dim = optional("feature_dim")
            return cls(
                normal_x=as_2d_array(saved["normal_x"]),
                labeled_x=as_2d_array(saved["labeled_x"]),
                labels=saved["labels"].astype(str),
                feature_dim=None if feature_dim is None else int(feature_dim),
                normal_groups=optional("normal_groups"),
                labeled_groups=optional("labeled_groups"),
            )

    def to_npz(self, npz_path) -> None:
        """from_npz で読める形で保存する(省略された項目は、保存しない)"""
        arrays = {"normal_x": self.normal_x, "labeled_x": self.labeled_x, "labels": self.labels}
        if self.feature_dim is not None:
            arrays["feature_dim"] = np.array(self.feature_dim)
        if self.normal_groups is not None:
            arrays["normal_groups"] = self.normal_groups
        if self.labeled_groups is not None:
            arrays["labeled_groups"] = self.labeled_groups
        np.savez(npz_path, **arrays)

    def window_counts(self) -> dict:
        """窓の件数(通常・異常。異常は状態ごとの数も)"""
        by_state = {str(label): int((self.labels == label).sum()) for label in sorted(set(self.labels))}
        return {"windows": int(len(self.normal_x) + len(self.labeled_x)), "normal": int(len(self.normal_x)),
                "abnormal": int(len(self.labeled_x)), "by_state": by_state}

    def subset(self, normal_rows, labeled_rows) -> "TrainingData":
        """指定した行だけを取り出した、新しいデータ(グループ・答えの列数も引き継ぐ)"""
        pick = lambda values, rows: None if values is None else values[rows]
        return TrainingData(
            self.normal_x[normal_rows], self.labeled_x[labeled_rows], self.labels[labeled_rows],
            self.feature_dim, pick(self.normal_groups, normal_rows), pick(self.labeled_groups, labeled_rows),
        )

    def split(self, test_ratio: float, seed: int):
        """学習用と評価用に分けて、(学習データ, 評価データ)を返す"""
        # 1. 通常データとラベル付きデータを、それぞれシャッフルして分ける
        rng = np.random.default_rng(seed)
        normal_train, normal_test = _split_rows(len(self.normal_x), test_ratio, rng)
        labeled_train, labeled_test = _split_rows(len(self.labeled_x), test_ratio, rng)

        # 2. 2つのTrainingDataにまとめる
        return self.subset(normal_train, labeled_train), self.subset(normal_test, labeled_test)


def _split_rows(row_count: int, test_ratio: float, rng) -> tuple:
    order = rng.permutation(row_count)
    test_count = max(1, int(row_count * test_ratio))
    return order[test_count:], order[:test_count]

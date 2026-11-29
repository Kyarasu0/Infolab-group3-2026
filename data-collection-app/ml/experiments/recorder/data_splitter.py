"""評価計画に従って、データを学習用と評価用に分ける

データに作業のグループ(normal_groups / labeled_groups)があれば、k分割のとき、同じ作業の窓を同じ fold に入れる
(同じ作業の窓は似ているので、学習用とテスト用に分かれると、成績が良く出すぎるため)。
"""
from collections import Counter

from sklearn.model_selection import GroupKFold, KFold, StratifiedGroupKFold, StratifiedKFold

from scenarios.training_data import TrainingData


def split_data(data: TrainingData, plan: dict):
    """(学習データ, 評価データ)の組を、順に返す"""
    # 1. holdout は、1回だけ分ける
    if plan["method"] == "holdout":
        yield data.split(plan["test_ratio"], plan["seed"])
        return

    # 2. kfold は、通常データとラベル付きデータを別々にk分割して、同じ番号どうしを組にする
    normal_folds = _kfold_indices(len(data.normal_x), plan, labels=None, groups=data.normal_groups)
    labeled_folds = _kfold_indices(len(data.labeled_x), plan, labels=data.labels, groups=data.labeled_groups)
    for (normal_train, normal_test), (labeled_train, labeled_test) in zip(normal_folds, labeled_folds):
        yield data.subset(normal_train, labeled_train), data.subset(normal_test, labeled_test)


def _kfold_indices(row_count: int, plan: dict, labels, groups=None) -> list:
    k = plan["k"]

    # 1. グループ(作業)があれば、同じグループを同じ fold に入れる
    if groups is not None:
        group_count = len(set(groups.tolist()))
        if k > group_count:
            raise ValueError(f"k={k} が、作業(グループ)の数({group_count})より大きいです")
        if labels is not None and plan.get("stratified", True):
            splitter = StratifiedGroupKFold(n_splits=k, shuffle=True, random_state=plan["seed"])
            return list(splitter.split(range(row_count), labels, groups))
        return list(GroupKFold(n_splits=k).split(range(row_count), groups=groups))

    # 2. ラベルがある側は、層化の指定があればラベルの比率をそろえる
    if labels is not None and plan.get("stratified", True):
        smallest_class_count = min(Counter(labels).values())
        if k > smallest_class_count:
            raise ValueError(f"k={k} が、最も少ないラベルのサンプル数({smallest_class_count})より大きいです")
        splitter = StratifiedKFold(n_splits=k, shuffle=True, random_state=plan["seed"])
        return list(splitter.split(range(row_count), labels))

    # 3. それ以外は、シャッフルして分ける
    if k > row_count:
        raise ValueError(f"k={k} が、サンプル数({row_count})より大きいです")
    return list(KFold(n_splits=k, shuffle=True, random_state=plan["seed"]).split(range(row_count)))

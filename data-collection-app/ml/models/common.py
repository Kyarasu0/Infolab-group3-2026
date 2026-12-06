"""各モデルで共通して使う補助関数(配列の整形・JSONの読み書き)"""
import json
from pathlib import Path

import numpy as np


def load_json(json_path) -> dict:
    # 1. JSONファイルを読み込んで辞書にする
    with open(json_path, encoding="utf-8") as json_file:
        return json.load(json_file)


def save_json(values: dict, json_path) -> None:
    # 1. 保存先フォルダが無ければ作る
    Path(json_path).parent.mkdir(parents=True, exist_ok=True)

    # 2. 辞書をJSONファイルに書き出す
    with open(json_path, "w", encoding="utf-8") as json_file:
        json.dump(values, json_file, ensure_ascii=False, indent=2)


def as_2d_array(values, allow_missing: bool = False) -> np.ndarray:
    """どんな次元の入力でも (サンプル数, 特徴量数) の2次元配列にそろえる

    - 1次元: 1サンプル分の特徴量として扱う
    - 3次元以上: サンプルごとに平坦化する(例: 時間窓 x チャンネル)
    - 空・形がそろっていない・数でない値・無限大は、日本語のエラーにする
    - 欠損(None / NaN)は、allow_missing=False ならエラー。True なら NaN のまま返す(予測時に埋めるため)
    """
    # 1. numpy配列にそろえる(形や中身がおかしいときは、日本語のエラーにする)
    try:
        array = np.asarray(values, dtype=np.float64)
    except ValueError as error:
        if "inhomogeneous" in str(error):
            raise ValueError("入力の形がそろっていません。サンプルごとに、特徴量の数を同じにしてください") from error
        raise ValueError("入力に、数でない値が含まれています。数か null だけを渡してください") from error
    except TypeError as error:
        raise ValueError("入力に、数でない値が含まれています。数か null だけを渡してください") from error

    # 2. 次元数に応じて2次元にする
    if array.ndim == 0:
        raise ValueError("スカラーは入力できません。配列を渡してください")
    array = array.reshape(1, -1) if array.ndim == 1 else array.reshape(array.shape[0], -1)

    # 3. 空・無限大・欠損を確認する
    if array.size == 0:
        raise ValueError("入力が空です。1サンプル以上、1特徴量以上を渡してください")
    if np.isinf(array).any():
        raise ValueError("入力に、無限大が含まれています")
    if not allow_missing and np.isnan(array).any():
        raise ValueError("入力に、欠損(null)が含まれています")
    return array

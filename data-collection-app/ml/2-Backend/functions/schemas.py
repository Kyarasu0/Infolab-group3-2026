"""APIの入力の形"""
from typing import Any, List, Optional

from pydantic import BaseModel


class ModeRequest(BaseModel):
    mode: str   # 3-Shared/concept/modes.json の名前


class TrainRequest(BaseModel):
    scenario: str
    parameters: Optional[dict] = None   # {モデル名: {パラメータ名: 値}}。画面で直した値で学習するとき


class PredictRequest(BaseModel):
    scenario: Optional[str] = None   # 省略すると、既定のシナリオ
    samples: List[Any]               # 1サンプル=1次元配列。サンプルの配列を渡す(次元数は自由)


class ExperimentRunRequest(BaseModel):
    scenario: str
    evaluation_plan: str
    parameters: Optional[dict] = None   # {モデル名: {パラメータ名: 値}} の上書き
    note: str = ""
    force: bool = False                 # true なら、実行済みでも、もう一度実行する


class IngestWindowsRequest(BaseModel):
    user_id: str
    windows: List[dict]   # collect.py の windows.csv の行(window_start, window_end, 特徴量…)


class IngestSessionRequest(BaseModel):
    id: int                       # アンケート側の作業の番号
    user_id: str
    started_at_ms: Optional[int] = None
    ended_at_ms: Optional[int] = None
    status: str = "active"
    end_reason: Optional[str] = None
    task_type: Optional[str] = None
    answers: List[dict] = []      # 開始・休憩・終了の答え(phase, answered_at_ms, fatigue, stress, …)


class ProcessRunRequest(BaseModel):
    force: bool = False   # true なら、学習済みの作業も、もう一度学習に回す


class ScopeRequest(BaseModel):
    user_id: Optional[str] = None   # 省略(null)なら全員(全体学習)。指定すると、その人だけ(個人学習)


class DetectionRequest(BaseModel):
    scenario: str                   # 検知モードで使う、1つのシナリオ


class PredictWindowsRequest(BaseModel):
    user_id: str
    session_id: Optional[int] = None
    windows: List[dict]                      # /api/ingest/windows と同じ形(windows.csv の行)
    notify_url: Optional[str] = None         # 異常と判定したら、ここへ通知する(省略なら、通知しない)


class SubtypeRequest(BaseModel):
    state: str                               # 個人用MLが判定した状態(fatigue / stress / both)
    samples: List[Any]                       # 問題データの列(feature_keys の順)。1サンプル=1次元配列
    feature_keys: Optional[List[str]] = None # 送る側の列の名前。全体用の学習と違えば409

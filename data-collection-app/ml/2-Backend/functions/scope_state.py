"""全体用MLの画面で選んだ「学習の対象」(全員 / ある1人)と、検知モードで使う1つのシナリオを持つ

学習の対象が「ある1人」のとき(個人学習)、学習データと成果物は、全体学習のものとは別の場所に保存する
(全体の検知用モデルを、上書きしないため)。検知(予測)は、いつも全体学習のモデルを使う。
"""
import re
import threading
from typing import Optional


class ScopeState:
    def __init__(self):
        self._lock = threading.Lock()
        self._user_id: Optional[str] = None

    @property
    def user_id(self) -> Optional[str]:
        return self._user_id

    def change(self, user_id: Optional[str]) -> None:
        with self._lock:
            self._user_id = user_id or None

    def folder_name(self) -> Optional[str]:
        """個人学習の保存先のフォルダ名(全体学習のときは None)。ファイル名に使えない文字は、_ にする"""
        return None if self._user_id is None else re.sub(r"[^A-Za-z0-9_-]", "_", self._user_id)


class DetectionState:
    def __init__(self, scenario: str):
        self._lock = threading.Lock()
        self._scenario = scenario

    @property
    def scenario(self) -> str:
        return self._scenario

    def change(self, scenario: str) -> None:
        with self._lock:
            self._scenario = scenario

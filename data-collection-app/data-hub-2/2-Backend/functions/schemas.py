"""APIが受け取る本文の形(3-Shared/README.md の「作る・編集するときに送るもの」)"""
from typing import Any, Optional

from pydantic import BaseModel, Field


class FeatureIn(BaseModel):
    name: str
    description: str = ""
    kind: str
    options: list[str] = Field(default_factory=list)
    min_value: Optional[float] = None
    max_value: Optional[float] = None
    unit: str = ""


class UserIn(BaseModel):
    user_id: str
    display_name: str = ""
    note: str = ""
    active: bool = True


class UserEdit(BaseModel):                                              # 送った項目だけ、書き換える
    display_name: Optional[str] = None
    note: Optional[str] = None
    active: Optional[bool] = None


class EnvironmentIn(BaseModel):
    name: str
    sensor: str = "adxl345"
    note: str = ""
    active: bool = True


class EnvironmentEdit(BaseModel):                                       # 送った項目だけ、書き換える
    name: Optional[str] = None
    sensor: Optional[str] = None
    note: Optional[str] = None
    active: Optional[bool] = None


class FormIn(BaseModel):
    name: str
    data_folder: Optional[str] = None                                   # 省略すると form-<id>
    before_feature_ids: list[int] = Field(default_factory=list)         # 開始前アンケート
    after_feature_ids: list[int] = Field(default_factory=list)          # 終了後アンケート


class SessionIn(BaseModel):
    form_id: int
    user_id: str
    environment_id: Optional[int] = None                                # 選んだ環境(選ばなければ None)
    before_values: dict[str, Any] = Field(default_factory=dict)         # 開始前アンケートの答え


class AnswerIn(BaseModel):
    values: dict[str, Any]

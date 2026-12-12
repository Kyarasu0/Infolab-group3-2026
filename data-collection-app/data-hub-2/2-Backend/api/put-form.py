"""
フォームの編集 (PUT /api/forms/{form_id}):
フォームの名前・保存先のフォルダ・開始前アンケートと終了後アンケートの特徴量の順を直す。
"""

from functions import database, form_service
from functions.schemas import FormIn


def put_form(form_id: int, body: FormIn) -> dict:
    """フォームの編集"""
    with database.connect() as conn:
        return form_service.update_form(conn, form_id, body.name, body.data_folder, body.before_feature_ids, body.after_feature_ids)

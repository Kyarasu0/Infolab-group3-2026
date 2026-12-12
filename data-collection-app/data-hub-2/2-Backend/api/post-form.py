"""
フォームの作成 (POST /api/forms):
名前・保存先のフォルダ・開始前アンケートと終了後アンケートの特徴量の順を決めて、フォームを新しく作る。
"""

from functions import database, form_service
from functions.schemas import FormIn


def post_form(body: FormIn) -> dict:
    """フォームの作成"""
    with database.connect() as conn:
        return form_service.create_form(conn, body.name, body.data_folder, body.before_feature_ids, body.after_feature_ids)

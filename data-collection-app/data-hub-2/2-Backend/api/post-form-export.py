"""
フォームの共有用の書き出し (POST /api/forms/{form_id}/export):
フォームの定義を、forms/<保存先>.json に書き出す(git に追加して push すれば、他の人も取り込める)。
"""

from functions import database, shared_form_service


def post_form_export(form_id: int) -> dict:
    """フォームの共有用の書き出し"""
    with database.connect() as conn:
        return shared_form_service.export_form(conn, form_id)

"""
フォームの削除 (DELETE /api/forms/{form_id}):
フォームと、その記録を消す(作業中のフォームは、消せない)。
"""

from functions import database, form_service


def delete_form(form_id: int) -> dict:
    """フォームの削除"""
    with database.connect() as conn:
        return form_service.delete_form(conn, form_id)

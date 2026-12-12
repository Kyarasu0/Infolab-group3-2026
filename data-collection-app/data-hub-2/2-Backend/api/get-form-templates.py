"""
共有されているフォームの一覧の取得 (GET /api/form-templates):
forms/ に置かれた共有ファイル(JSON)と、取り込めるか(new / imported / conflict / invalid)を返す。
"""

from functions import database, shared_form_service


def get_form_templates() -> list:
    """共有されているフォームの一覧の取得"""
    with database.connect() as conn:
        return shared_form_service.list_templates(conn)

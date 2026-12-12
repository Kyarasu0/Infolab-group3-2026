"""
共有されているフォームの取り込み (POST /api/form-templates/{file_name}/import):
forms/ の共有ファイルから、特徴量(無いもの)とフォームを作る。同じものがあれば、何もせず、そのフォームを返す。定義が違えば409。
"""

from functions import database, shared_form_service


def post_form_template_import(file_name: str) -> dict:
    """共有されているフォームの取り込み"""
    with database.connect() as conn:
        return shared_form_service.import_template(conn, file_name)

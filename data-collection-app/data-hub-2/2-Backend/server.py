"""data-hub-2 バックエンドの入口(フォームの作成・作業の計測・各項目の入力)

APIの一覧(名前・メソッド・パス・担当のファイル)は、フロントと共有する 3-Shared/api-list.json に書く。
各APIの処理は api/ に、1 API = 1 ファイル = 1 関数で置く(例: api/get-features.py の get_features)。
このファイルは、起動と登録だけを持つ。

起動(data-hub-2/ で実行):
    PYTHONPATH=2-Backend .venv/bin/uvicorn server:app --app-dir 2-Backend --port 8010

【ファイル全体の流れ】
1. アプリの作成
2. 失敗(AppError)を、{"detail": 日本語の理由} のHTTPエラーにする
3. APIの登録(api-list.json の各APIを、api/ の関数に結びつける)
"""
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from functions.api_list_loader import load_api_list
from functions.api_registry import register_apis
from functions.backend_settings import ALLOWED_ORIGINS
from functions.errors import AppError

# 1. アプリの作成
app = FastAPI(title="data-hub-2 backend")
app.add_middleware(CORSMiddleware, allow_origins=ALLOWED_ORIGINS, allow_methods=["*"], allow_headers=["*"])


# 2. 失敗を、日本語の理由つきのHTTPエラーにする
@app.exception_handler(AppError)
async def handle_app_error(request: Request, error: AppError) -> JSONResponse:
    return JSONResponse(status_code=error.status_code, content={"detail": error.message})


# 3. APIの登録
register_apis(app, load_api_list())

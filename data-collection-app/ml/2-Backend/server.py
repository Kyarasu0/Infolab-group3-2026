"""機械学習バックエンドの入口(フロントエンドと、通知用バックエンドの両方から呼ばれる)

APIの一覧(名前・メソッド・パス・担当のファイル・使えるモード)は、フロントと共有する
3-Shared/api-list.json に書く。各APIの処理は api/ に、1 API = 1 ファイル = 1 関数で置く
(例: api/get-health.py の get_health)。このファイルは、起動と登録だけを持つ。
モードや実行中の処理などの共有する状態は functions/app_state.py に、1か所だけ置く。

起動(ml/ で実行):
    PYTHONPATH=. .venv/bin/uvicorn server:app --app-dir 2-Backend --port 8000

【ファイル全体の流れ】
1. アプリの作成
2. APIの登録(api-list.json の各APIを、api/ の関数に結びつける)
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from functions import process_loader
from functions.api_list_loader import load_api_list
from functions.api_registry import register_apis
from functions.backend_settings import (ALLOWED_ORIGINS, FORWARD_INTERVAL_SEC, GLOBAL_URL, ORCHESTRATOR_ENABLED,
                                        ROLE, USER_ID)
from functions.global_forwarder import GlobalForwarder


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 起動したら、作業終了を見て学習を始める見張りを動かす(止まるときに止める)
    if ORCHESTRATOR_ENABLED:
        process_loader.get_orchestrator().start()

    # 個人用で、送り先(ML_GLOBAL_URL)があれば、終了した作業のデータを、全体用MLへ送る見張りも動かす
    forwarder = None
    if ROLE == "personal" and GLOBAL_URL:
        forwarder = GlobalForwarder(GLOBAL_URL, USER_ID, FORWARD_INTERVAL_SEC)
        forwarder.start()
    yield
    if forwarder:
        forwarder.stop()
    process_loader.reset_orchestrator()


# 1. アプリの作成
app = FastAPI(title="Typing fatigue/stress ML backend", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=ALLOWED_ORIGINS,
                   allow_methods=["*"], allow_headers=["*"])

# 2. APIの登録
register_apis(app, load_api_list())

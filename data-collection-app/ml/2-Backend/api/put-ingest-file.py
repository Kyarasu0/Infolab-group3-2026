"""
計測ファイルの取り込み (PUT /api/ingest/file?path=<フォーム保存先>/<利用者>/<日付>/...):
data-hub-2 が送ってくる計測のファイル(sessions.json・windows.csv・raw/*.npz など)を、ml/data/ の同じ場所に置く。
全体用(ML_ROLE=global)だけが受け取る。
"""
import os
from pathlib import Path, PurePosixPath

from fastapi import HTTPException, Request

from functions import backend_settings

ALLOWED_SUFFIXES = {".json", ".csv", ".npz", ".txt"}     # データベース(.db)や、実行できるファイルは、置かせない
MAX_BYTES = 64 * 1024 * 1024
MAX_DEPTH = 6                                            # フォルダ/利用者/日付/raw/ファイル、まで


def safe_relative_path(text: str) -> PurePosixPath:
    """送られた場所を検査して、ml/data/ の中の相対パスにする(外に出る・上書きしてはいけない場所は、断る)"""
    if not text or "\\" in text or text.startswith("/"):
        raise HTTPException(400, f"場所が正しくありません: {text!r}")
    path = PurePosixPath(text)
    if any(part in ("", ".", "..") or part.startswith(".") for part in path.parts):
        raise HTTPException(400, f"場所に使えない部分があります: {text!r}")
    if len(path.parts) < 2 or len(path.parts) > MAX_DEPTH:
        raise HTTPException(400, f"フォルダの中のファイルだけ置けます(深さ 2〜{MAX_DEPTH}): {text!r}")
    if path.suffix.lower() not in ALLOWED_SUFFIXES:
        raise HTTPException(400, f"置けないファイルの種類です(使えるのは {sorted(ALLOWED_SUFFIXES)}): {text!r}")
    return path


async def put_ingest_file(request: Request, path: str) -> dict:
    """ファイルを、同じ名前で置く(同じ場所に送り直したら、上書きする)"""
    # 1. 全体用だけが受け取る
    if backend_settings.ROLE != "global":
        raise HTTPException(403, "ファイルを受け取れるのは、全体用(ML_ROLE=global)だけです")
    # 2. 置く場所を検査する
    relative = safe_relative_path(path)
    target = Path(backend_settings.DATA_DIR) / relative
    # 3. 中身を受け取る(大きすぎれば断る)
    body = await request.body()
    if len(body) > MAX_BYTES:
        raise HTTPException(413, f"大きすぎます({len(body)} バイト。上限 {MAX_BYTES})")
    # 4. 一時ファイルに書いてから、置き換える(途中で切れても、半端なファイルが残らない)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".part")
    temporary.write_bytes(body)
    os.replace(temporary, target)
    return {"path": relative.as_posix(), "bytes": len(body)}

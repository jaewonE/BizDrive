"""사진 업로드 및 조회."""
import mimetypes
from pathlib import PurePosixPath

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool

from app.adapters import get_storage
from app.adapters.local.queue import dispatch_upload
from app.ports import AlreadyExists

router = APIRouter(prefix="/_local/storage", include_in_schema=False)


def _check_put_key(key: str) -> None:
    parts = PurePosixPath(key).parts
    if len(parts) < 2 or parts[0] not in ("originals", "receipts") or ".." in parts:
        raise HTTPException(404)


def _check_get_key(key: str) -> None:
    parts = PurePosixPath(key).parts
    if len(parts) < 2 or parts[0] not in ("originals", "receipts", "crops") or ".." in parts:
        raise HTTPException(404)


@router.put("/{key:path}", dependencies=[Depends(_check_put_key)])
async def put_object(key: str, size: int, sha256: str, request: Request) -> Response:
    body = await request.body()
    try:
        await run_in_threadpool(get_storage().put_checked, key, body, size, sha256)
    except AlreadyExists:
        return Response(status_code=412)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    dispatch_upload(key, size)
    return Response(status_code=200)


@router.get("/{key:path}", dependencies=[Depends(_check_get_key)])
def get_object(key: str) -> Response:
    try:
        body = get_storage().get(key)
    except (FileNotFoundError, IsADirectoryError, ValueError) as exc:
        raise HTTPException(404) from exc
    return Response(body, media_type=mimetypes.guess_type(key)[0] or "application/octet-stream",
                    headers={"Cache-Control": "private, max-age=3600"})

"""개발 환경에서만 붙는 업로드·조회 주소. 배포하면 S3가 대신한다."""
import mimetypes

from fastapi import APIRouter, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool

from app.adapters import get_storage
from app.adapters.local.queue import dispatch, s3_notification
from app.ports import AlreadyExists

router = APIRouter(prefix="/_local/storage", include_in_schema=False)


@router.put("/{key:path}")
async def put_object(key: str, size: int, sha256: str, request: Request) -> Response:
    body = await request.body()
    try:
        await run_in_threadpool(get_storage().put_checked, key, body, size, sha256)
    except AlreadyExists:
        return Response(status_code=412)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if key.startswith(("originals/", "receipts/")):
        dispatch(s3_notification(key, size))
    return Response(status_code=200)


@router.get("/{key:path}")
def get_object(key: str) -> Response:
    try:
        body = get_storage().get(key)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(404) from exc
    return Response(body, media_type=mimetypes.guess_type(key)[0] or "application/octet-stream")

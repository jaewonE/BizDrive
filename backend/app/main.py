import importlib
import logging
import pkgutil
import re
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.types import ASGIApp, Receive, Scope, Send

from app import api as api_package
from app import worker
from app.adapters.local.storage import request_base_url
from app.config import get_settings
from app.db import DbWaking, transaction
from app.errors import ApiError

settings = get_settings()
log = logging.getLogger(__name__)
HOST = re.compile(
    r"(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]*[a-zA-Z0-9])?"
    r"(?:\.[a-zA-Z0-9](?:[a-zA-Z0-9-]*[a-zA-Z0-9])?)*\.?|\[[0-9a-fA-F:]+\])(?::[0-9]{1,5})?"
)


def valid_host(host: str) -> bool:
    if not HOST.fullmatch(host):
        return False
    try:
        port = urlsplit(f"http://{host}").port
    except ValueError:
        return False
    return port is None or port > 0


class RequestBaseMiddleware:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        hosts = [value.decode("latin-1") for name, value in scope["headers"] if name == b"host"]
        if len(hosts) != 1 or not valid_host(hosts[0]):
            await JSONResponse({"code": "VALIDATION", "message": "잘못된 접속 주소입니다"}, 400)(
                scope, receive, send
            )
            return
        token = request_base_url.set(f'{scope["scheme"]}://{hosts[0]}')
        try:
            await self.app(scope, receive, send)
        finally:
            request_base_url.reset(token)


def warmup():
    try:
        worker.warm_up()
    except Exception as exc:  # noqa: BLE001 - 예열 실패는 기동을 막지 않는다
        log.warning("OCR 예열 실패: %s", type(exc).__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    threading.Thread(target=warmup, daemon=True, name="ocr-warmup").start()
    try:
        await run_in_threadpool(worker.recover_pending)
    except Exception as exc:  # noqa: BLE001 - DB 실패는 기동을 막지 않는다
        log.warning("분석 작업 복구 실패: %s", type(exc).__name__)
    yield


app = FastAPI(title="BizDrive API", version="1.0.0", lifespan=lifespan)
app.add_middleware(RequestBaseMiddleware)
app.add_middleware(
    CORSMiddleware, allow_origins=settings.cors_origins.split(","), allow_methods=["*"], allow_headers=["*"],
    expose_headers=["X-Blank-Distance-Count", "Content-Disposition", "Retry-After"], max_age=3600)


@app.exception_handler(DbWaking)
def db_waking(_: Request, __: DbWaking) -> JSONResponse:
    return JSONResponse({"code": "DB_WAKING", "message": "DB에 연결할 수 없습니다. 잠시 후 다시 시도해 주세요"}, 503,
                        headers={"Retry-After": "3"})


@app.exception_handler(ApiError)
def api_error(_: Request, exc: ApiError) -> JSONResponse:
    return JSONResponse(jsonable_encoder(exc.body()), exc.status)


@app.exception_handler(RequestValidationError)
def invalid_request(_: Request, exc: RequestValidationError) -> JSONResponse:
    errors = [{"loc": e["loc"], "msg": e["msg"]} for e in exc.errors()]
    return JSONResponse({"code": "VALIDATION", "message": "입력값을 확인해 주세요", "details": {"errors": errors}}, 422)


@app.get("/v1/health")
def health() -> dict[str, str]:
    with transaction() as conn:
        conn.execute("SELECT 1")
    return {"status": "ok"}


# app/api 아래 모듈에 router가 있으면 자동으로 붙는다. 이 파일을 고칠 필요가 없다.
for module in pkgutil.iter_modules(api_package.__path__):
    router = getattr(importlib.import_module(f"app.api.{module.name}"), "router", None)
    if router is not None:
        app.include_router(router)


@app.api_route("/v1", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"],
               include_in_schema=False)
@app.api_route("/v1/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"],
               include_in_schema=False)
def api_not_found():
    return JSONResponse({"code": "NOT_FOUND", "message": "찾을 수 없습니다"}, 404)


if Path(settings.web_dist).is_dir():
    app.mount("/", StaticFiles(directory=settings.web_dist, html=True), name="web")

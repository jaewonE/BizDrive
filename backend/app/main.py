import importlib
import pkgutil

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import api as api_package
from app.config import get_settings
from app.db import DbWaking, transaction
from app.errors import ApiError

settings = get_settings()
app = FastAPI(title="BizDrive API", version="1.0.0")
app.add_middleware(
    CORSMiddleware, allow_origins=settings.cors_origins.split(","), allow_methods=["*"], allow_headers=["*"],
    expose_headers=["X-Blank-Distance-Count", "Content-Disposition", "Retry-After"], max_age=3600)


@app.exception_handler(DbWaking)
def db_waking(_: Request, __: DbWaking) -> JSONResponse:
    return JSONResponse({"code": "DB_WAKING", "message": "서버를 깨우는 중입니다. 잠시만 기다려 주세요"}, 503,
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
    if module.name == "local_storage" and settings.adapters != "local":
        continue
    router = getattr(importlib.import_module(f"app.api.{module.name}"), "router", None)
    if router is not None:
        app.include_router(router)

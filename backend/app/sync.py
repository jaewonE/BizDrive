"""ERP 마스터 데이터를 DB에 반영하고 비용 계정을 캐시한다. 외부가 멈춰도 마지막 값으로 동작한다."""
import logging
import threading
import time

from app.adapters.rest.external import RestMasterData
from app.config import get_settings
from app.db import transaction
from app.errors import ApiError
from app.ports import ExternalExpenseCategory, MasterData
from app.store.maintenance_defaults import ensure_policy

log = logging.getLogger(__name__)
TTL_S = 600
_last_sync = 0.0

_cat_lock = threading.Lock()
_cat_cache: list[ExternalExpenseCategory] | None = None
_cat_fetched_at = 0.0


def sync_employees(source: MasterData) -> None:
    employees = source.employees()
    if not employees:
        raise ValueError("ERP 조직도가 비어 있습니다")
    with transaction() as conn, conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO employee (employee_no, name, department, active) VALUES (%s, %s, %s, %s) "
            "ON CONFLICT (employee_no) DO UPDATE SET name = EXCLUDED.name, department = EXCLUDED.department, "
            "active = EXCLUDED.active, synced_at = now()",
            [(e.employee_no, e.name, e.department, e.active) for e in employees],
        )
        cur.execute(
            "UPDATE employee SET active = false WHERE active AND NOT (employee_no = ANY(%s))",
            ([e.employee_no for e in employees],),
        )


def import_corporate_vehicles(source: MasterData) -> int:
    """처음 한 번 쓰는 가져오기. 이후에는 관리자 화면이 원본이므로 기존 차량을 덮어쓰지 않는다."""
    added = 0
    with transaction() as conn, conn.cursor() as cur:
        for v in source.corporate_vehicles():
            cur.execute(
                "INSERT INTO vehicle (kind, plate_no, model) SELECT 'CORPORATE', %s, %s WHERE NOT EXISTS "
                "(SELECT 1 FROM vehicle WHERE kind = 'CORPORATE' AND plate_no = %s)",
                (v.plate_no, v.model, v.plate_no),
            )
            added += cur.rowcount
        for v in source.corporate_vehicles():
            ensure_policy(conn, v.model)
    return added


def refresh_if_stale() -> None:
    """직원 목록을 조회하기 전에 부른다. 실패해도 예외를 내지 않는다."""
    global _last_sync
    if time.monotonic() - _last_sync < TTL_S and _last_sync:
        return
    try:
        sync_employees(RestMasterData(get_settings()))
    except Exception:
        log.exception("ERP 조직도를 가져오지 못해 저장된 값을 쓴다")
    _last_sync = time.monotonic()


def get_expense_categories(source: MasterData | None = None) -> list[ExternalExpenseCategory]:
    """ERP 비용 계정 목록. 10분 메모리 캐시, 실패하면 마지막 값, 없으면 503."""
    global _cat_cache, _cat_fetched_at
    now = time.monotonic()
    with _cat_lock:
        if _cat_cache is not None and (now - _cat_fetched_at) < TTL_S:
            return _cat_cache
    try:
        fresh = (source or RestMasterData(get_settings())).expense_categories()
    except Exception:
        log.exception("ERP 비용 계정을 가져오지 못했습니다")
        with _cat_lock:
            if _cat_cache is not None:
                return _cat_cache
        raise ApiError(503, "ERP_UNAVAILABLE", "비용 계정 목록을 불러오지 못했습니다")
    with _cat_lock:
        _cat_cache = fresh
        _cat_fetched_at = time.monotonic()
        return _cat_cache


def clear_expense_categories_cache() -> None:
    global _cat_cache, _cat_fetched_at
    with _cat_lock:
        _cat_cache = None
        _cat_fetched_at = 0.0


if __name__ == "__main__":
    src = RestMasterData(get_settings())
    sync_employees(src)
    print(f"법인차량 {import_corporate_vehicles(src)}대 추가")

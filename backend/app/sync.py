"""외부 REST의 마스터 데이터를 DB에 반영한다. 외부가 멈춰도 마지막으로 받은 값으로 동작한다."""
import logging
import time

from app.adapters.rest.external import RestMasterData
from app.config import get_settings
from app.db import transaction
from app.ports import MasterData

log = logging.getLogger(__name__)
TTL_S = 600
_last_sync = 0.0


def sync_people_and_projects(source: MasterData) -> None:
    employees, projects = source.employees(), source.projects()
    with transaction() as conn, conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO employee (employee_no, name, department, active) VALUES (%s, %s, %s, %s) "
            "ON CONFLICT (employee_no) DO UPDATE SET name = EXCLUDED.name, department = EXCLUDED.department, "
            "active = EXCLUDED.active, synced_at = now()",
            [(e.employee_no, e.name, e.department, e.active) for e in employees])
        cur.execute("UPDATE employee SET active = false WHERE active AND NOT (employee_no = ANY(%s))",
                    ([e.employee_no for e in employees],))
        cur.executemany(
            "INSERT INTO project (code, name, active) VALUES (%s, %s, %s) "
            "ON CONFLICT (code) DO UPDATE SET name = EXCLUDED.name, active = EXCLUDED.active",
            [(p.code, p.name, p.active) for p in projects])
        cur.execute("UPDATE project SET active = false WHERE active AND NOT (code = ANY(%s))",
                    ([p.code for p in projects],))


def import_corporate_vehicles(source: MasterData) -> int:
    """처음 한 번 쓰는 가져오기. 이후에는 관리자 화면이 원본이므로 기존 차량을 덮어쓰지 않는다."""
    added = 0
    with transaction() as conn, conn.cursor() as cur:
        for v in source.corporate_vehicles():
            cur.execute(
                "INSERT INTO vehicle (kind, plate_no, model) SELECT 'CORPORATE', %s, %s WHERE NOT EXISTS "
                "(SELECT 1 FROM vehicle WHERE kind = 'CORPORATE' AND plate_no = %s)", (v.plate_no, v.model, v.plate_no))
            added += cur.rowcount
    return added


def refresh_if_stale() -> None:
    """직원·프로젝트 목록을 조회하기 전에 부른다. 실패해도 예외를 내지 않는다."""
    global _last_sync
    if time.monotonic() - _last_sync < TTL_S and _last_sync:
        return
    try:
        sync_people_and_projects(RestMasterData(get_settings()))
    except Exception:
        log.exception("외부 마스터 데이터를 가져오지 못해 저장된 값을 쓴다")
    _last_sync = time.monotonic()


if __name__ == "__main__":
    src = RestMasterData(get_settings())
    sync_people_and_projects(src)
    print(f"법인차량 {import_corporate_vehicles(src)}대 추가")

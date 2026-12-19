"""아직 명세가 없는 외부 API를 대신하는 임시 REST 서버. 모든 값은 가상이다.

단독 실행: uv run uvicorn app.external_mock.app:app --port 8100
"""
from fastapi import FastAPI, Query

app = FastAPI(title="임시 외부 API (조직도 · 프로젝트 · 법인차량)")

_EMPLOYEES = [
    ("E1001", "김민지", "영업팀"), ("E1002", "이준호", "영업팀"), ("E1003", "박서연", "기술지원팀"),
    ("E1004", "최도윤", "기술지원팀"), ("E1005", "정하은", "연구개발팀"), ("E1006", "강지훈", "연구개발팀"),
    ("E1007", "윤채원", "P&C팀"), ("E1008", "임현우", "P&C팀"), ("E1009", "한소율", "재무팀"),
    ("E1010", "오시우", "품질관리팀"),
]
_PROJECTS = [
    ("P26-001", "용인 검사라인 구축"), ("P26-002", "아산 외관검사 장비 개선"), ("P26-003", "오창 설비 유지보수"),
    ("P26-004", "신규 고객 발굴"), ("P26-005", "사내 업무"),
]
_MODELS = ["카니발", "아이오닉 5", "K5", "쏘렌토", "그랜저", "코나", "스타리아", "투싼", "트레일블레이저",
           "토레스", "EV6", "아반떼", "싼타페", "싼타페", "K3"]


def _page(rows: list[dict], page: int, size: int) -> dict:
    start = (page - 1) * size
    return {"data": rows[start:start + size], "page": page, "total": len(rows)}


@app.get("/org/v1/employees")
def employees(page: int = Query(1, ge=1), size: int = Query(100, ge=1, le=500)) -> dict:
    return _page([{"employeeNo": n, "employeeName": e, "departmentName": d, "useYn": "Y"}
                  for n, e, d in _EMPLOYEES], page, size)


@app.get("/project/v1/projects")
def projects(page: int = Query(1, ge=1), size: int = Query(100, ge=1, le=500)) -> dict:
    return _page([{"projectCode": c, "projectName": n, "useYn": "Y"} for c, n in _PROJECTS], page, size)


@app.get("/fleet/v1/vehicles")
def vehicles(page: int = Query(1, ge=1), size: int = Query(100, ge=1, le=500)) -> dict:
    # 번호판 끝 두 자리 = 평가 사진 번호(일괄 등록의 자동 짝짓기에 쓴다)
    return _page([{"plateNumber": f"00가10{i:02d}", "modelName": m} for i, m in enumerate(_MODELS, 1)],
                 page, size)

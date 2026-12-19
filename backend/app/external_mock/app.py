"""ERP API를 대신하는 임시 REST 서버. 모든 값은 가상이다.

단독 실행: uv run uvicorn app.external_mock.app:app --port 8100
"""
from fastapi import FastAPI, Query

app = FastAPI(title="임시 ERP API (조직도 · 프로젝트 · 법인차량 · 비용 계정)")

_ORG_CHART = [
    {
        "DeptSeq": 10,
        "UppDeptSeq": 0,
        "DeptName": "경영지원본부",
        "employees": [{"EmpName": "윤채원"}, {"EmpName": "임현우"}],
        "children": [
            {
                "DeptSeq": 11,
                "UppDeptSeq": 10,
                "DeptName": "재무팀",
                "employees": [{"EmpName": "한소율"}],
                "children": [],
            },
            {
                "DeptSeq": 12,
                "UppDeptSeq": 10,
                "DeptName": "품질관리팀",
                "employees": [{"EmpName": "오시우"}],
                "children": [],
            },
        ],
    },
    {
        "DeptSeq": 20,
        "UppDeptSeq": 0,
        "DeptName": "사업본부",
        "employees": [],
        "children": [
            {
                "DeptSeq": 21,
                "UppDeptSeq": 20,
                "DeptName": "영업팀",
                "employees": [{"EmpName": "김민지"}, {"EmpName": "이준호"}],
                "children": [],
            },
            {
                "DeptSeq": 22,
                "UppDeptSeq": 20,
                "DeptName": "기술지원팀",
                "employees": [{"EmpName": "박서연"}, {"EmpName": "최도윤"}],
                "children": [],
            },
            {
                "DeptSeq": 23,
                "UppDeptSeq": 20,
                "DeptName": "연구개발팀",
                "employees": [{"EmpName": "정하은"}, {"EmpName": "강지훈"}],
                "children": [],
            },
        ],
    },
]

_PROJECTS = [
    {
        "PJTNo": "P26-001",
        "PJTName": "용인 검사라인 구축",
        "PJTTypeSeq": 1,
        "RegDate": "20260105",
        "PlanFrDate": "20260110",
        "PlanToDate": "20261231",
        "ISComplete": "0",
    },
    {
        "PJTNo": "P26-002",
        "PJTName": "아산 외관검사 장비 개선",
        "PJTTypeSeq": 1,
        "RegDate": "20260201",
        "PlanFrDate": "20260210",
        "PlanToDate": "20261130",
        "ISComplete": "0",
    },
    {
        "PJTNo": "P26-003",
        "PJTName": "오창 설비 유지보수",
        "PJTTypeSeq": 2,
        "RegDate": "20260301",
        "PlanFrDate": "20260305",
        "PlanToDate": "20261231",
        "ISComplete": "0",
    },
    {
        "PJTNo": "P26-004",
        "PJTName": "신규 고객 발굴",
        "PJTTypeSeq": 3,
        "RegDate": "20260315",
        "PlanFrDate": "20260320",
        "PlanToDate": "20261231",
        "ISComplete": "0",
    },
    {
        "PJTNo": "P26-005",
        "PJTName": "사내 업무 지원",
        "PJTTypeSeq": 3,
        "RegDate": "20260102",
        "PlanFrDate": "20260102",
        "PlanToDate": "20261231",
        "ISComplete": "0",
    },
    {
        "PJTNo": "P25-099",
        "PJTName": "용인 1차 검사라인 완료",
        "PJTTypeSeq": 1,
        "RegDate": "20250110",
        "PlanFrDate": "20250201",
        "PlanToDate": "20251220",
        "ISComplete": "1",
    },
]

_VEHICLE_SPECS = [
    (1, "00가1001", "기아", "카니발", "승합", "운행 중", ""),
    (2, "00가1002", "현대", "아이오닉 5", "SUV", "운행 중", ""),
    (3, "00가1003", "기아", "K5", "승용", "운행 중", ""),
    (4, "00가1004", "기아", "쏘렌토", "SUV", "운행 중", ""),
    (5, "00가1005", "현대", "그랜저", "승용", "운행 중", ""),
    (6, "00가1006", "현대", "코나", "SUV", "운행 중", ""),
    (7, "00가1007", "현대", "스타리아", "승합", "운행 중", ""),
    (8, "00가1008", "현대", "투싼", "SUV", "운행 중", ""),
    (9, "00가1009", "쉐보레", "트레일블레이저", "SUV", "운행 중", ""),
    (10, "00가1010", "KG모빌리티", "토레스", "SUV", "운행 중", ""),
    (11, "00가1011", "기아", "EV6", "SUV", "운행 중", ""),
    (12, "00가1012", "현대", "아반떼", "승용", "운행 중", ""),
    (13, "00가1013", "현대", "싼타페", "SUV", "운행 중", ""),
    (14, "00가1014", "현대", "싼타페", "SUV", "운행 중", ""),
    (15, "00가1015", "기아", "K3", "승용", "운행 중", ""),
    (16, "00가1099", "현대", "쏘나타", "승용", "반납", "임시 비활성 차량"),
]

_EXPENSE_CATEGORIES = [
    {"account": "(판)여비교통비", "sub_accounts": ["국내출장비", "국내숙박비", "시내교통비", "유류비", "통행료"]},
    {"account": "(판)복리후생비", "sub_accounts": ["식대", "음료대"]},
    {"account": "(판)통신비", "sub_accounts": ["이동통신비", "인터넷사용료"]},
    {"account": "(판)소모품비", "sub_accounts": ["사무용품", "전산소모품"]},
    {"account": "(판)지급수수료", "sub_accounts": ["주차비", "세차비"]},
    {"account": "(판)교육훈련비", "sub_accounts": ["세미나참가비", "도서구입비"]},
    {"account": "(판)차량유지비", "sub_accounts": ["수선비", "검사비"]},
]


@app.get("/org-chart")
def org_chart() -> list[dict]:
    return _ORG_CHART


@app.get("/projects/search")
def search_projects(
    q: str = Query(..., min_length=2, max_length=50),
    limit: int = Query(10, ge=1, le=10),
) -> dict:
    needle = q.strip().lower()
    matched = [p for p in _PROJECTS if needle in p["PJTNo"].lower() or needle in p["PJTName"].lower()]
    return {"items": matched[:limit]}


@app.get("/vehicles")
def vehicles() -> list[dict]:
    # 번호판 끝 두 자리 = 평가 사진 번호(일괄 등록의 자동 짝짓기에 쓴다)
    return [
        {
            "no": no,
            "plate_number": plate,
            "manufacturer": maker,
            "model": model,
            "vehicle_type": vtype,
            "status": status,
            "note": note,
        }
        for no, plate, maker, model, vtype, status, note in _VEHICLE_SPECS
    ]


@app.get("/expense-categories")
def expense_categories() -> list[dict]:
    return _EXPENSE_CATEGORIES

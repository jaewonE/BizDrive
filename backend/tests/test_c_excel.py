"""작업 C: 법인·개인 엑셀 출력 및 공개용 양식 생성 시험."""

from __future__ import annotations

import io
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import openpyxl
import pytest
from lxml import etree

from app.contracts import (
    CorporateRow,
    ExcelEmployee,
    ExcelRefuel,
    ExcelVehicle,
    PersonalRow,
    TooManyRows,
)
from app.excel.corporate import ExcelVerificationError, _verify_corporate, corporate_log
from app.excel.personal import _verify_personal, personal_expense
from scripts.make_public_templates import sanitize_corporate, sanitize_personal

REPO_ROOT = Path(__file__).resolve().parents[2]
CORP_ORIG = REPO_ROOT / "private" / "templates" / "corporate-original.xlsx"
PERS_ORIG = REPO_ROOT / "private" / "templates" / "personal-original.xlsx"

SEOUL = ZoneInfo("Asia/Seoul")
MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
X14_NS = "http://schemas.microsoft.com/office/spreadsheetml/2009/9/main"
XM_NS = "http://schemas.microsoft.com/office/excel/2006/main"
NS = {"s": MAIN_NS, "x14": X14_NS, "xm": XM_NS}

skip_no_corp = pytest.mark.skipif(not CORP_ORIG.exists(), reason="원본 법인 양식이 없습니다.")
skip_no_pers = pytest.mark.skipif(not PERS_ORIG.exists(), reason="원본 개인 양식이 없습니다.")


def _sample_corporate_row(
    idx: int,
    *,
    dep_odo: int | None = 25086,
    arr_odo: int | None = 25214,
    dist: int | None = 128,
    refuels: list[ExcelRefuel] | None = None,
) -> CorporateRow:
    base = datetime(2026, 12, 1, 9, 0, tzinfo=SEOUL) + timedelta(days=idx % 28)
    return CorporateRow(
        started_at=base,
        ended_at=base + timedelta(hours=2),
        department="개발팀",
        name=f"테스트직원{idx + 1}",
        departure_odo_km=dep_odo,
        arrival_odo_km=arr_odo,
        distance_km=dist,
        destinations=["용인", "아산", "오창"] if idx == 0 else ["본사"],
        refuels=refuels if refuels is not None else [],
    )


def _sample_personal_row(
    idx: int,
    *,
    day: date | None = None,
    account_title: str = "여비교통비",
    work_type: str | None = "외근",
    client_name: str | None = "본사",
    distance_km: int | None = 128,
    fuel_cost: int | None = 24320,
    toll: int | None = 5000,
) -> PersonalRow:
    return PersonalRow(
        day=day or date(2026, 12, 1 + (idx % 28)),
        account_title=account_title,
        work_type=work_type,
        client_name=client_name,
        origin="서울",
        waypoints=["판교"] if idx == 0 else [],
        destination="수원",
        distance_km=distance_km,
        fuel_cost=fuel_cost,
        toll=toll,
        parking=None,
        per_diem=None,
        holiday_work=None,
        etc_amount=None,
        project_name="BizDrive",
        note="현장 방문" if idx == 0 else None,
    )


@skip_no_corp
def test_corporate_basic_and_blank_distance() -> None:
    template = CORP_ORIG.read_bytes()
    vehicle = ExcelVehicle(plate_no="12가3456", model="카니발")
    rows = [
        _sample_corporate_row(
            0,
            dep_odo=25086,
            arr_odo=25214,
            dist=128,
            refuels=[
                ExcelRefuel(liters=45.2, amount=78000, card_type="CORPORATE"),
                ExcelRefuel(liters=10.0, amount=18000, card_type="PERSONAL"),
            ],
        ),
        _sample_corporate_row(1, dep_odo=25214, arr_odo=25200, dist=None),
        _sample_corporate_row(2, dep_odo=25214, arr_odo=25214, dist=0),
    ]

    result = corporate_log(template, vehicle, rows)
    wb = openpyxl.load_workbook(io.BytesIO(result), data_only=True)
    assert wb.sheetnames == ["Sheet1"]
    ws = wb["Sheet1"]
    assert ws["A1"].value == "업무용 차량 운행기록부 (12가3456 / 카니발)"
    assert ws["A5"].value == "12/01"
    assert ws["B5"].value == "09:00"
    assert ws["G5"].value == 25086
    assert ws["H5"].value == 25214
    assert ws["I5"].value == 128
    assert ws["J5"].value == "용인/아산/오창"
    assert ws["K5"].value == "45.2 / 78,000\n10 / 18,000"
    assert ws["L5"].value == "법인\n개인"

    # 거리 None은 빈 칸, 0km는 0
    assert ws["I6"].value is None
    assert ws["I7"].value == 0


@skip_no_corp
def test_corporate_28_rows_splits_into_two_sheets() -> None:
    template = CORP_ORIG.read_bytes()
    vehicle = ExcelVehicle(plate_no="34나5678", model="쏘렌토")
    rows = [_sample_corporate_row(i, dist=10) for i in range(28)]

    result = corporate_log(template, vehicle, rows)
    wb = openpyxl.load_workbook(io.BytesIO(result), data_only=True)
    assert wb.sheetnames == ["Sheet1", "Sheet1 (2)"]
    assert wb["Sheet1"]["A1"].value == "업무용 차량 운행기록부 (34나5678 / 쏘렌토)"
    assert wb["Sheet1 (2)"]["A1"].value == "업무용 차량 운행기록부 (34나5678 / 쏘렌토)"
    assert wb["Sheet1"]["F31"].value == "테스트직원27"
    assert wb["Sheet1 (2)"]["F5"].value == "테스트직원28"
    assert wb["Sheet1 (2)"]["F6"].value is None


@skip_no_corp
def test_corporate_over_500_rows_raises() -> None:
    template = CORP_ORIG.read_bytes()
    vehicle = ExcelVehicle(plate_no="12가3456", model="카니발")
    rows = [_sample_corporate_row(i, dist=1) for i in range(501)]
    with pytest.raises(TooManyRows):
        corporate_log(template, vehicle, rows)


@skip_no_pers
def test_personal_basic_math_dropdowns_logo_and_no_j_formula() -> None:
    template = PERS_ORIG.read_bytes()
    employee = ExcelEmployee(name="홍길동", department="플랫폼팀")
    rows = [
        _sample_personal_row(
            0,
            day=date(2026, 12, 19),
            account_title="여비교통비",
            work_type="외근",
            client_name="본사",
            distance_km=128,
            fuel_cost=24320,
            toll=5000,
        ),
        _sample_personal_row(
            1,
            day=date(2026, 12, 20),
            account_title="기타",
            work_type="본사",
            client_name="기타",
            distance_km=None,
            fuel_cost=None,
            toll=3000,
        ),
    ]

    result = personal_expense(template, employee, "2026-12", rows)

    with zipfile.ZipFile(io.BytesIO(result), "r") as zf:
        names = set(zf.namelist())
        assert "xl/calcChain.xml" not in names
        assert "xl/drawings/vmlDrawing1.vml" in names
        assert "xl/media/image1.png" in names
        assert "calcChain.xml" not in zf.read("[Content_Types].xml").decode("utf-8")
        assert "calcChain.xml" not in zf.read("xl/_rels/workbook.xml.rels").decode("utf-8")

        s1 = etree.fromstring(zf.read("xl/worksheets/sheet1.xml"))
        assert len(s1.findall(".//x14:dataValidation", NS)) == 4
        for rnum in range(10, 81):
            j_cell = s1.find(f".//s:sheetData/s:row[@r='{rnum}']/s:c[@r='J{rnum}']", NS)
            assert j_cell is None or j_cell.find("s:f", NS) is None
        # B·P열과 7행 수식 유지 확인
        assert s1.find(".//s:c[@r='B10']/s:f", NS) is not None
        assert s1.find(".//s:c[@r='B12']/s:f", NS).attrib.get("ref") == "B12:B80"
        assert s1.find(".//s:c[@r='P10']/s:f", NS) is not None
        assert s1.find(".//s:c[@r='P11']/s:f", NS).attrib.get("ref") == "P11:P80"
        assert s1.find(".//s:c[@r='I7']/s:f", NS) is not None
        assert s1.find(".//s:c[@r='J7']/s:f", NS).attrib.get("ref") == "J7:P7"

    wb_val = openpyxl.load_workbook(io.BytesIO(result), data_only=True)
    ws = wb_val["개인경비 청구 내역서"]
    assert ws["A4"].value == "플랫폼팀"
    assert ws["B4"].value == "홍길동"
    assert ws["B10"].value == "토요일"
    assert ws["C10"].value == "여비교통비"
    assert ws["D10"].value == "외    근"
    assert ws["I10"].value == 128
    assert ws["J10"].value == 24320
    assert ws["K10"].value == 5000
    assert ws["P10"].value == 29320
    assert (ws["F10"].value, ws["G10"].value, ws["H10"].value) == ("서울", "판교", "수원")
    assert ws["Q10"].value == "BizDrive"
    assert ws["R10"].value == "현장 방문"

    # 2번째 행: 공백 포함 드롭다운 문자열, 거리 None은 빈 칸, 유류비 None도 빈 칸
    assert ws["C11"].value == "기         타"
    assert ws["D11"].value == "본    사"
    assert ws["I11"].value is None
    assert ws["J11"].value is None
    assert ws["K11"].value == 3000
    assert ws["P11"].value == 3000

    # 7행 월 합계
    assert ws["I7"].value == 128
    assert ws["J7"].value == 24320
    assert ws["K7"].value == 8000
    assert ws["P7"].value == 32320


@skip_no_pers
def test_personal_72_rows_expands_to_120_and_updates_print_area() -> None:
    template = PERS_ORIG.read_bytes()
    employee = ExcelEmployee(name="김테스트", department="운영팀")
    rows = [
        _sample_personal_row(i, distance_km=10, fuel_cost=2000, toll=500)
        for i in range(72)
    ]

    result = personal_expense(template, employee, "2026-12", rows)

    with zipfile.ZipFile(io.BytesIO(result), "r") as zf:
        assert "xl/calcChain.xml" not in zf.namelist()
        assert "xl/drawings/vmlDrawing1.vml" in zf.namelist()
        assert "xl/media/image1.png" in zf.namelist()

        s1 = etree.fromstring(zf.read("xl/worksheets/sheet1.xml"))
        assert len(s1.findall(".//x14:dataValidation", NS)) == 4
        assert s1.find(".//s:c[@r='B12']/s:f", NS).attrib.get("ref") == "B12:B120"
        assert s1.find(".//s:c[@r='P11']/s:f", NS).attrib.get("ref") == "P11:P120"
        # 81~120행 공유 수식 슬레이브 유지, J열 수식 없음
        for rnum in range(10, 121):
            j_cell = s1.find(f".//s:sheetData/s:row[@r='{rnum}']/s:c[@r='J{rnum}']", NS)
            assert j_cell is None or j_cell.find("s:f", NS) is None
        assert s1.find(".//s:c[@r='P81']/s:f", NS).attrib.get("si") == "2"
        assert s1.find(".//s:c[@r='B120']/s:f", NS).attrib.get("si") == "3"

        wb_xml = etree.fromstring(zf.read("xl/workbook.xml"))
        print_area = wb_xml.find(".//s:definedName[@name='_xlnm.Print_Area']", NS)
        assert print_area is not None and print_area.text is not None
        assert "$A$1:$R$120" in print_area.text

    wb_val = openpyxl.load_workbook(io.BytesIO(result), data_only=True)
    ws = wb_val["개인경비 청구 내역서"]
    assert ws["I81"].value == 10
    assert ws["J81"].value == 2000
    assert ws["P81"].value == 2500
    assert ws["I7"].value == 720
    assert ws["J7"].value == 144000
    assert ws["K7"].value == 36000
    assert ws["P7"].value == 180000


@skip_no_pers
def test_personal_over_111_rows_raises() -> None:
    template = PERS_ORIG.read_bytes()
    employee = ExcelEmployee(name="김테스트", department="운영팀")
    rows = [_sample_personal_row(i) for i in range(112)]
    with pytest.raises(TooManyRows):
        personal_expense(template, employee, "2026-12", rows)


@skip_no_corp
@skip_no_pers
def test_make_public_templates_strips_pii_and_preserves_features() -> None:
    corp_orig = CORP_ORIG.read_bytes()
    pers_orig = PERS_ORIG.read_bytes()

    corp_pub = sanitize_corporate(corp_orig)
    pers_pub = sanitize_personal(pers_orig)

    for pub in (corp_pub, pers_pub):
        with zipfile.ZipFile(io.BytesIO(pub), "r") as zf:
            core = etree.fromstring(zf.read("docProps/core.xml"))
            for elem in core:
                if etree.QName(elem).localname in ("creator", "lastModifiedBy"):
                    assert not (elem.text and elem.text.strip())

    # 개인 공개 양식의 목록 E열에서 본사·기타는 유지하고 나머지는 가상 이름으로 치환
    wb = openpyxl.load_workbook(io.BytesIO(pers_pub), data_only=True)
    ws_list = wb["목록"]
    clients = [ws_list.cell(r, 5).value for r in range(2, ws_list.max_row + 1) if ws_list.cell(r, 5).value]
    assert "본사" in clients
    assert "기타" in clients
    virtual = [c for c in clients if c not in ("본사", "기타")]
    assert len(virtual) == 34
    assert all(c.startswith("가상거래처 ") for c in virtual)

    # 공개 양식으로 실제 출력도 정상 동작해야 한다
    out = personal_expense(
        pers_pub,
        ExcelEmployee(name="홍길동", department="개발팀"),
        "2026-12",
        [_sample_personal_row(0)],
    )
    assert len(out) > 0


@skip_no_corp
@skip_no_pers
def test_empty_rows_supported() -> None:
    corp = corporate_log(CORP_ORIG.read_bytes(), ExcelVehicle(plate_no="12가3456", model="카니발"), [])
    wb_c = openpyxl.load_workbook(io.BytesIO(corp), data_only=True)
    assert wb_c.sheetnames == ["Sheet1"]
    assert wb_c["Sheet1"]["A1"].value == "업무용 차량 운행기록부 (12가3456 / 카니발)"

    pers = personal_expense(
        PERS_ORIG.read_bytes(),
        ExcelEmployee(name="홍길동", department="개발팀"),
        "2026-12",
        [],
    )
    wb_p = openpyxl.load_workbook(io.BytesIO(pers), data_only=True)
    assert wb_p["개인경비 청구 내역서"]["P7"].value == 0


@skip_no_corp
@skip_no_pers
def test_verification_detects_mismatch() -> None:
    corp_bytes = corporate_log(
        CORP_ORIG.read_bytes(),
        ExcelVehicle(plate_no="12가3456", model="카니발"),
        [_sample_corporate_row(0, dist=128)],
    )
    with pytest.raises(ExcelVerificationError):
        _verify_corporate(corp_bytes, [_sample_corporate_row(0, dist=999)])

    pers_bytes = personal_expense(
        PERS_ORIG.read_bytes(),
        ExcelEmployee(name="홍길동", department="개발팀"),
        "2026-12",
        [_sample_personal_row(0, distance_km=128, fuel_cost=24320, toll=5000)],
    )
    with pytest.raises(ExcelVerificationError):
        _verify_personal(
            pers_bytes,
            [_sample_personal_row(0, distance_km=128, fuel_cost=10000, toll=5000)],
            80,
        )

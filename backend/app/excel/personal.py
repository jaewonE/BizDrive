"""개인차량 경비 정산서 엑셀 출력 (lxml로 시트 XML만 수정해 드롭다운·바닥글 로고 보존)."""

from __future__ import annotations

import copy
import io
import re
import warnings
import zipfile
from collections.abc import Sequence
from datetime import date, datetime
from zoneinfo import ZoneInfo

import openpyxl
from lxml import etree

from app.contracts import ExcelEmployee, PersonalRow, TooManyRows
from app.excel.corporate import ExcelVerificationError

MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
X14_NS = "http://schemas.microsoft.com/office/spreadsheetml/2009/9/main"
XM_NS = "http://schemas.microsoft.com/office/excel/2006/main"
XML_NS = "http://www.w3.org/XML/1998/namespace"
NS = {"s": MAIN_NS, "x14": X14_NS, "xm": XM_NS}

FIRST_DATA_ROW = 10
DEFAULT_LAST_ROW = 80
EXPANDED_LAST_ROW = 120
DEFAULT_CAPACITY = DEFAULT_LAST_ROW - FIRST_DATA_ROW + 1  # 71
MAX_PERSONAL_ROWS = EXPANDED_LAST_ROW - FIRST_DATA_ROW + 1  # 111

EXCEL_EPOCH = date(1899, 12, 30)
SEOUL_TZ = ZoneInfo("Asia/Seoul")
KOREAN_WEEKDAYS = ("월요일", "화요일", "수요일", "목요일", "금요일", "토요일", "일요일")


def _excel_serial(d: date) -> int:
    return (d - EXCEL_EPOCH).days


def _strip_ws(text: str) -> str:
    return "".join(text.split())


def _tag(local: str) -> str:
    return f"{{{MAIN_NS}}}{local}"


def _col_letters(ref: str) -> str:
    return "".join(ch for ch in ref if ch.isalpha())


def _row_number(ref: str) -> int:
    return int("".join(ch for ch in ref if ch.isdigit()))


def _load_list_lookups(zf: zipfile.ZipFile) -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
    """목록 시트의 A(계정과목), C(외근/출장), E(업체명) 공백 포함 원본 문자열 사전을 읽는다."""
    sst: list[str] = []
    if "xl/sharedStrings.xml" in zf.namelist():
        ss_root = etree.fromstring(zf.read("xl/sharedStrings.xml"))
        sst = ["".join(si.itertext()) for si in ss_root.findall("s:si", NS)]

    s2_root = etree.fromstring(zf.read("xl/worksheets/sheet2.xml"))
    accounts: dict[str, str] = {}
    work_types: dict[str, str] = {}
    clients: dict[str, str] = {}

    for cell in s2_root.findall(".//s:sheetData/s:row/s:c", NS):
        ref = cell.attrib.get("r", "")
        if not ref:
            continue
        rnum = _row_number(ref)
        if rnum < 2:
            continue
        col = _col_letters(ref)
        if col not in ("A", "C", "E"):
            continue
        cell_type = cell.attrib.get("t")
        val: str | None = None
        if cell_type == "s":
            v = cell.find("s:v", NS)
            if v is not None and v.text is not None:
                val = sst[int(v.text)]
        elif cell_type == "inlineStr":
            is_el = cell.find("s:is", NS)
            if is_el is not None:
                val = "".join(is_el.itertext())
        else:
            v = cell.find("s:v", NS)
            if v is not None and v.text is not None:
                val = v.text
        if not val or not val.strip():
            continue
        key = _strip_ws(val)
        if col == "A":
            accounts[key] = val
        elif col == "C":
            work_types[key] = val
        elif col == "E":
            clients[key] = val

    return accounts, work_types, clients


def _normalize_choice(value: str | None, lookup: dict[str, str]) -> str | None:
    if value is None or not value.strip():
        return None
    return lookup.get(_strip_ws(value), value)


def _find_or_create_cell(row_el: etree._Element, col: str, rnum: int) -> etree._Element:
    ref = f"{col}{rnum}"
    for cell in row_el.findall("s:c", NS):
        if cell.attrib.get("r") == ref:
            return cell
    cell = etree.Element(_tag("c"), r=ref)
    row_el.append(cell)
    return cell


def _clear_cell_value(cell: etree._Element, *, keep_formula: bool = False) -> None:
    for child in list(cell):
        local = etree.QName(child).localname
        if keep_formula and local == "f":
            continue
        cell.remove(child)
    if not keep_formula:
        cell.attrib.pop("t", None)


def _set_inline_str(cell: etree._Element, text: str | None) -> None:
    _clear_cell_value(cell, keep_formula=False)
    if text is None or text == "":
        return
    cell.attrib["t"] = "inlineStr"
    is_el = etree.SubElement(cell, _tag("is"))
    t_el = etree.SubElement(is_el, _tag("t"))
    if text != text.strip() or "  " in text:
        t_el.attrib[f"{{{XML_NS}}}space"] = "preserve"
    t_el.text = text


def _set_number(cell: etree._Element, value: int | None) -> None:
    _clear_cell_value(cell, keep_formula=False)
    if value is None:
        return
    v_el = etree.SubElement(cell, _tag("v"))
    v_el.text = str(int(value))


def _set_formula_cached(cell: etree._Element, value: int | str, *, is_str: bool = False) -> None:
    """셀의 <f> 수식은 유지하고 캐시 값 <v>만 갱신한다."""
    for child in list(cell):
        if etree.QName(child).localname != "f":
            cell.remove(child)
    if is_str:
        cell.attrib["t"] = "str"
    else:
        cell.attrib.pop("t", None)
    v_el = etree.SubElement(cell, _tag("v"))
    v_el.text = str(value)


def _expand_rows_to_120(sheet_root: etree._Element) -> None:
    """72~111건일 때 80행 서식을 복사해 120행까지 확장하고 공유 수식·범위를 맞춘다."""
    sheet_data = sheet_root.find("s:sheetData", NS)
    if sheet_data is None:
        raise ExcelVerificationError("sheetData 요소를 찾을 수 없습니다.")

    row_80 = sheet_data.find(f"s:row[@r='{DEFAULT_LAST_ROW}']", NS)
    if row_80 is None:
        raise ExcelVerificationError("80행 요소를 찾을 수 없습니다.")

    # 기존 81행 이상 빈 행을 제거한다.
    for existing in list(sheet_data.findall("s:row", NS)):
        if int(existing.attrib["r"]) > DEFAULT_LAST_ROW:
            sheet_data.remove(existing)

    # B12:B80 -> B12:B120, P11:P80 -> P11:P120 공유 수식 범위 확장
    for cell in sheet_data.findall(".//s:c", NS):
        f_el = cell.find("s:f", NS)
        if f_el is None or f_el.attrib.get("t") != "shared":
            continue
        f_ref = f_el.attrib.get("ref", "")
        if f_ref == f"B12:B{DEFAULT_LAST_ROW}":
            f_el.attrib["ref"] = f"B12:B{EXPANDED_LAST_ROW}"
        elif f_ref == f"P11:P{DEFAULT_LAST_ROW}":
            f_el.attrib["ref"] = f"P11:P{EXPANDED_LAST_ROW}"

    # 80행을 복사해 81..120행 생성
    template_row = copy.deepcopy(row_80)
    for rnum in range(DEFAULT_LAST_ROW + 1, EXPANDED_LAST_ROW + 1):
        new_row = copy.deepcopy(template_row)
        new_row.attrib["r"] = str(rnum)
        for cell in new_row.findall("s:c", NS):
            col = _col_letters(cell.attrib["r"])
            cell.attrib["r"] = f"{col}{rnum}"
            if col == "J":
                _clear_cell_value(cell, keep_formula=False)
            elif col in ("B", "P"):
                # 공유 수식 슬레이브(<f t="shared" si="..."/>)는 유지하고 값만 비운다.
                f_el = cell.find("s:f", NS)
                if f_el is not None:
                    f_el.attrib.pop("ref", None)
                    f_el.text = None
                _clear_cell_value(cell, keep_formula=True)
            else:
                _clear_cell_value(cell, keep_formula=False)
        sheet_data.append(new_row)

    # dimension, conditionalFormatting, x14:dataValidations 범위 확장
    dim = sheet_root.find("s:dimension", NS)
    if dim is not None and "ref" in dim.attrib:
        dim.attrib["ref"] = re.sub(r"\d+$", str(EXPANDED_LAST_ROW), dim.attrib["ref"])

    for cf in sheet_root.findall("s:conditionalFormatting", NS):
        sqref = cf.attrib.get("sqref", "")
        if str(DEFAULT_LAST_ROW) in sqref:
            cf.attrib["sqref"] = sqref.replace(str(DEFAULT_LAST_ROW), str(EXPANDED_LAST_ROW))

    for sqref_el in sheet_root.findall(".//x14:dataValidation/xm:sqref", NS):
        if sqref_el.text and f"{DEFAULT_LAST_ROW}" in sqref_el.text:
            sqref_el.text = sqref_el.text.replace(f"{DEFAULT_LAST_ROW}", f"{EXPANDED_LAST_ROW}")


def _update_workbook_ranges(wb_bytes: bytes, last_row: int) -> bytes:
    if last_row == DEFAULT_LAST_ROW:
        return wb_bytes
    root = etree.fromstring(wb_bytes)
    for dn in root.findall(".//s:definedNames/s:definedName", NS):
        name = dn.attrib.get("name", "")
        if name in ("_xlnm.Print_Area", "_xlnm._FilterDatabase") and dn.text:
            dn.text = dn.text.replace(f"$R${DEFAULT_LAST_ROW}", f"$R${last_row}")
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def _strip_calc_chain_from_content_types(ct_bytes: bytes) -> bytes:
    root = etree.fromstring(ct_bytes)
    for elem in list(root):
        if elem.attrib.get("PartName") == "/xl/calcChain.xml":
            root.remove(elem)
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def _strip_calc_chain_from_rels(rels_bytes: bytes) -> bytes:
    root = etree.fromstring(rels_bytes)
    for elem in list(root):
        target = elem.attrib.get("Target", "")
        rel_type = elem.attrib.get("Type", "")
        if target.endswith("calcChain.xml") or rel_type.endswith("/calcChain"):
            root.remove(elem)
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def _row_expense_sum(row: PersonalRow) -> int:
    return sum(
        v
        for v in (
            row.fuel_cost,
            row.toll,
            row.parking,
            row.per_diem,
            row.holiday_work,
            row.etc_amount,
        )
        if v is not None
    )


def _verify_personal(xlsx_bytes: bytes, rows: Sequence[PersonalRow], last_row: int) -> None:
    with zipfile.ZipFile(io.BytesIO(xlsx_bytes), "r") as zf:
        names = set(zf.namelist())
        if "xl/calcChain.xml" in names:
            raise ExcelVerificationError("calcChain.xml이 제거되지 않았습니다.")
        if "xl/drawings/vmlDrawing1.vml" not in names or "xl/media/image1.png" not in names:
            raise ExcelVerificationError("바닥글 로고가 유실되었습니다.")
        s1_root = etree.fromstring(zf.read("xl/worksheets/sheet1.xml"))
        dvs = s1_root.findall(".//x14:dataValidation", NS)
        if len(dvs) != 4:
            raise ExcelVerificationError(f"드롭다운 개수 불일치: {len(dvs)} != 4")
        for rnum in range(FIRST_DATA_ROW, last_row + 1):
            j_cell = s1_root.find(f".//s:sheetData/s:row[@r='{rnum}']/s:c[@r='J{rnum}']", NS)
            if j_cell is not None and j_cell.find("s:f", NS) is not None:
                raise ExcelVerificationError(f"J{rnum}에 수식이 남아 있습니다.")

    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="Data Validation extension is not supported")
        wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes), data_only=True)
    ws = wb["개인경비 청구 내역서"]

    expected_dist = sum(r.distance_km for r in rows if r.distance_km is not None)
    expected_fuel = sum(r.fuel_cost for r in rows if r.fuel_cost is not None)
    expected_toll = sum(r.toll for r in rows if r.toll is not None)
    expected_parking = sum(r.parking for r in rows if r.parking is not None)
    expected_per_diem = sum(r.per_diem for r in rows if r.per_diem is not None)
    expected_holiday = sum(r.holiday_work for r in rows if r.holiday_work is not None)
    expected_etc = sum(r.etc_amount for r in rows if r.etc_amount is not None)
    expected_total = sum(_row_expense_sum(r) for r in rows)

    actual_rows = 0
    for idx in range(last_row - FIRST_DATA_ROW + 1):
        rnum = FIRST_DATA_ROW + idx
        day_val = ws.cell(rnum, 1).value
        if day_val is not None:
            actual_rows += 1
        if idx < len(rows):
            row = rows[idx]
            dist_val = ws.cell(rnum, 9).value
            if row.distance_km is None and dist_val is not None:
                raise ExcelVerificationError(f"I{rnum} 거리는 빈 칸이어야 합니다: {dist_val!r}")
            if row.distance_km is not None and dist_val != row.distance_km:
                raise ExcelVerificationError(f"I{rnum} 거리 불일치: {dist_val!r} != {row.distance_km}")
            p_val = ws.cell(rnum, 16).value
            exp_p = _row_expense_sum(row)
            if p_val != exp_p:
                raise ExcelVerificationError(f"P{rnum} 행 합계 불일치: {p_val!r} != {exp_p}")

    if actual_rows != len(rows):
        raise ExcelVerificationError(f"개인경비 정산서 행 수 불일치: {actual_rows} != {len(rows)}")

    summary_checks = [
        ("I7", ws["I7"].value, expected_dist),
        ("J7", ws["J7"].value, expected_fuel),
        ("K7", ws["K7"].value, expected_toll),
        ("L7", ws["L7"].value, expected_parking),
        ("M7", ws["M7"].value, expected_per_diem),
        ("N7", ws["N7"].value, expected_holiday),
        ("O7", ws["O7"].value, expected_etc),
        ("P7", ws["P7"].value, expected_total),
    ]
    for ref, actual, expected in summary_checks:
        if (actual or 0) != expected:
            raise ExcelVerificationError(f"{ref} 월 합계 불일치: {actual!r} != {expected}")


def personal_expense(
    template: bytes,
    employee: ExcelEmployee,
    month: str,
    rows: Sequence[PersonalRow],
) -> bytes:
    """개인차량 경비 정산서 양식에 행을 채워 xlsx bytes로 반환한다."""
    _ = month  # 계약 시그니처 유지 (시트 날짜는 각 행의 day에 기록)
    if len(rows) > MAX_PERSONAL_ROWS:
        raise TooManyRows(f"개인차량 경비 정산은 한 번에 {MAX_PERSONAL_ROWS}건까지 출력할 수 있습니다.")

    last_row = EXPANDED_LAST_ROW if len(rows) > DEFAULT_CAPACITY else DEFAULT_LAST_ROW
    today_serial = _excel_serial(datetime.now(SEOUL_TZ).date())

    with zipfile.ZipFile(io.BytesIO(template), "r") as zin:
        account_map, work_type_map, client_map = _load_list_lookups(zin)
        s1_root = etree.fromstring(zin.read("xl/worksheets/sheet1.xml"))

        if last_row > DEFAULT_LAST_ROW:
            _expand_rows_to_120(s1_root)

        sheet_data = s1_root.find("s:sheetData", NS)
        if sheet_data is None:
            raise ExcelVerificationError("sheetData 요소를 찾을 수 없습니다.")

        row_map = {int(r.attrib["r"]): r for r in sheet_data.findall("s:row", NS)}

        # 4행: 사용부서(A4), 작성자(B4), 작성일자(C4: TODAY() 수식 유지 + 캐시값 갱신)
        row_4 = row_map[4]
        _set_inline_str(_find_or_create_cell(row_4, "A", 4), employee.department)
        _set_inline_str(_find_or_create_cell(row_4, "B", 4), employee.name)
        _set_formula_cached(_find_or_create_cell(row_4, "C", 4), today_serial, is_str=False)

        # 데이터 행 10..last_row
        sum_dist = 0
        sum_fuel = 0
        sum_toll = 0
        sum_parking = 0
        sum_per_diem = 0
        sum_holiday = 0
        sum_etc = 0
        sum_total = 0

        for rnum in range(FIRST_DATA_ROW, last_row + 1):
            row_el = row_map[rnum]
            idx = rnum - FIRST_DATA_ROW
            if idx < len(rows):
                item = rows[idx]
                row_sum = _row_expense_sum(item)
                if item.distance_km is not None:
                    sum_dist += item.distance_km
                if item.fuel_cost is not None:
                    sum_fuel += item.fuel_cost
                if item.toll is not None:
                    sum_toll += item.toll
                if item.parking is not None:
                    sum_parking += item.parking
                if item.per_diem is not None:
                    sum_per_diem += item.per_diem
                if item.holiday_work is not None:
                    sum_holiday += item.holiday_work
                if item.etc_amount is not None:
                    sum_etc += item.etc_amount
                sum_total += row_sum

                _set_number(_find_or_create_cell(row_el, "A", rnum), _excel_serial(item.day))
                _set_formula_cached(
                    _find_or_create_cell(row_el, "B", rnum),
                    KOREAN_WEEKDAYS[item.day.weekday()],
                    is_str=True,
                )
                _set_inline_str(
                    _find_or_create_cell(row_el, "C", rnum),
                    _normalize_choice(item.account_title, account_map),
                )
                _set_inline_str(
                    _find_or_create_cell(row_el, "D", rnum),
                    _normalize_choice(item.work_type, work_type_map),
                )
                _set_inline_str(
                    _find_or_create_cell(row_el, "E", rnum),
                    _normalize_choice(item.client_name, client_map),
                )
                _set_inline_str(_find_or_create_cell(row_el, "F", rnum), item.origin)
                waypoints = "/".join(w.strip() for w in item.waypoints if w and w.strip()) or None
                _set_inline_str(_find_or_create_cell(row_el, "G", rnum), waypoints)
                _set_inline_str(_find_or_create_cell(row_el, "H", rnum), item.destination)
                _set_number(_find_or_create_cell(row_el, "I", rnum), item.distance_km)
                _set_number(_find_or_create_cell(row_el, "J", rnum), item.fuel_cost)
                _set_number(_find_or_create_cell(row_el, "K", rnum), item.toll)
                _set_number(_find_or_create_cell(row_el, "L", rnum), item.parking)
                _set_number(_find_or_create_cell(row_el, "M", rnum), item.per_diem)
                _set_number(_find_or_create_cell(row_el, "N", rnum), item.holiday_work)
                _set_number(_find_or_create_cell(row_el, "O", rnum), item.etc_amount)
                _set_formula_cached(_find_or_create_cell(row_el, "P", rnum), row_sum, is_str=False)
                _set_inline_str(_find_or_create_cell(row_el, "Q", rnum), item.project_name)
                _set_inline_str(_find_or_create_cell(row_el, "R", rnum), item.note)
            else:
                # 빈 행도 J열 수식은 반드시 제거하고 B·P열 수식 캐시값을 비움/0으로 정리한다.
                for col in ("A", "C", "D", "E", "F", "G", "H", "I", "J", "K", "L", "M", "N", "O", "Q", "R"):
                    cell = row_el.find(f"s:c[@r='{col}{rnum}']", NS)
                    if cell is not None:
                        _clear_cell_value(cell, keep_formula=False)
                _set_formula_cached(_find_or_create_cell(row_el, "B", rnum), "", is_str=True)
                _set_formula_cached(_find_or_create_cell(row_el, "P", rnum), 0, is_str=False)

        # 7행 합계 수식 유지 + 계산값(<v>) 채우기
        row_7 = row_map[7]
        for col, total in (
            ("I", sum_dist),
            ("J", sum_fuel),
            ("K", sum_toll),
            ("L", sum_parking),
            ("M", sum_per_diem),
            ("N", sum_holiday),
            ("O", sum_etc),
            ("P", sum_total),
        ):
            _set_formula_cached(_find_or_create_cell(row_7, col, 7), total, is_str=False)

        new_s1 = etree.tostring(s1_root, xml_declaration=True, encoding="UTF-8", standalone=True)

        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zout:
            for info in zin.infolist():
                if info.filename == "xl/calcChain.xml":
                    continue
                data = zin.read(info.filename)
                if info.filename == "xl/worksheets/sheet1.xml":
                    data = new_s1
                elif info.filename == "xl/workbook.xml":
                    data = _update_workbook_ranges(data, last_row)
                elif info.filename == "[Content_Types].xml":
                    data = _strip_calc_chain_from_content_types(data)
                elif info.filename == "xl/_rels/workbook.xml.rels":
                    data = _strip_calc_chain_from_rels(data)
                zout.writestr(info, data)

    result = out.getvalue()
    _verify_personal(result, rows, last_row)
    return result

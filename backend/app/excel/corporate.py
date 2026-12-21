"""법인차량 운행기록부 엑셀 출력."""

from __future__ import annotations

import io
import math
from collections.abc import Sequence
from copy import copy

import openpyxl

from app.contracts import CorporateRow, ExcelRefuel, ExcelVehicle, TooManyRows

MAX_CORPORATE_ROWS = 500
ROWS_PER_SHEET = 27
FIRST_DATA_ROW = 5
LAST_DATA_ROW = FIRST_DATA_ROW + ROWS_PER_SHEET - 1  # 31

_CARD_LABELS = {
    "CORPORATE": "법인",
    "PERSONAL": "개인",
}


class ExcelVerificationError(RuntimeError):
    """생성한 엑셀을 다시 열어 검산했을 때 기대값과 다르면 발생한다."""


def _format_refuel_line(refuel: ExcelRefuel) -> str:
    liters = ""
    if refuel.liters is not None:
        liters = f"{refuel.liters:.3f}".rstrip("0").rstrip(".")
    amount = f"{refuel.amount:,}" if refuel.amount is not None else ""
    if not liters and not amount:
        return ""
    return f"{liters} / {amount}".strip()


def _format_refuels(refuels: Sequence[ExcelRefuel]) -> tuple[str | None, str | None]:
    if not refuels:
        return None, None
    fuel_lines = [_format_refuel_line(r) for r in refuels]
    card_lines = [_CARD_LABELS.get(r.card_type, "") if r.card_type else "" for r in refuels]
    fuel_text = "\n".join(line for line in fuel_lines if line) or None
    card_text = "\n".join(line for line in card_lines if line) or None
    return fuel_text, card_text


def _enable_wrap(cell) -> None:
    align = copy(cell.alignment)
    align.wrap_text = True
    cell.alignment = align


def _write_row(ws, row_idx: int, row: CorporateRow) -> None:
    ws.cell(row_idx, 1, row.started_at.strftime("%m/%d"))
    ws.cell(row_idx, 2, row.started_at.strftime("%H:%M"))
    ws.cell(row_idx, 3, row.ended_at.strftime("%m/%d") if row.ended_at is not None else None)
    ws.cell(row_idx, 4, row.ended_at.strftime("%H:%M") if row.ended_at is not None else None)
    ws.cell(row_idx, 5, row.department)
    ws.cell(row_idx, 6, row.name)
    ws.cell(row_idx, 7, row.departure_odo_km)
    ws.cell(row_idx, 8, row.arrival_odo_km)
    ws.cell(row_idx, 9, row.distance_km)

    destinations = "/".join(part.strip() for part in row.destinations if part and part.strip())
    ws.cell(row_idx, 10, destinations or None)

    fuel_text, card_text = _format_refuels(row.refuels)
    fuel_cell = ws.cell(row_idx, 11, fuel_text)
    card_cell = ws.cell(row_idx, 12, card_text)
    if fuel_text and "\n" in fuel_text:
        _enable_wrap(fuel_cell)
    if card_text and "\n" in card_text:
        _enable_wrap(card_cell)


def _verify_corporate(xlsx_bytes: bytes, rows: Sequence[CorporateRow]) -> None:
    expected_sheets = max(1, math.ceil(len(rows) / ROWS_PER_SHEET))
    expected_distance = sum(r.distance_km for r in rows if r.distance_km is not None)

    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes), data_only=True)
    if len(wb.worksheets) != expected_sheets:
        raise ExcelVerificationError(
            f"법인 운행기록부 시트 수 불일치: {len(wb.worksheets)} != {expected_sheets}"
        )

    actual_rows = 0
    actual_distance = 0
    row_cursor = 0
    for ws in wb.worksheets:
        for r_idx in range(FIRST_DATA_ROW, LAST_DATA_ROW + 1):
            start_date = ws.cell(r_idx, 1).value
            if start_date is None or start_date == "/":
                continue
            actual_rows += 1
            dist_val = ws.cell(r_idx, 9).value
            expected_row = rows[row_cursor] if row_cursor < len(rows) else None
            row_cursor += 1
            if expected_row is not None and expected_row.distance_km is None:
                if dist_val is not None:
                    raise ExcelVerificationError(
                        f"{ws.title}!I{r_idx} 거리는 빈 칸이어야 합니다: {dist_val!r}"
                    )
            elif dist_val is not None:
                actual_distance += int(dist_val)

    if actual_rows != len(rows):
        raise ExcelVerificationError(f"법인 운행기록부 행 수 불일치: {actual_rows} != {len(rows)}")
    if actual_distance != expected_distance:
        raise ExcelVerificationError(
            f"법인 운행기록부 주행거리 합계 불일치: {actual_distance} != {expected_distance}"
        )


def corporate_log(
    template: bytes,
    vehicle: ExcelVehicle,
    rows: Sequence[CorporateRow],
) -> bytes:
    """법인차량 운행기록부 양식에 행을 채워 xlsx bytes로 반환한다."""
    if len(rows) > MAX_CORPORATE_ROWS:
        raise TooManyRows(f"법인차량 운행기록은 한 번에 {MAX_CORPORATE_ROWS}건까지 출력할 수 있습니다.")

    wb = openpyxl.load_workbook(io.BytesIO(template))
    base_ws = wb.active
    base_title = base_ws.title
    base_ws["A1"] = f"업무용 차량 운행기록부 ({vehicle.plate_no} / {vehicle.model})"

    sheet_count = max(1, math.ceil(len(rows) / ROWS_PER_SHEET))
    sheets = [base_ws]
    for page in range(1, sheet_count):
        copied = wb.copy_worksheet(base_ws)
        copied.title = f"{base_title} ({page + 1})"
        sheets.append(copied)

    for idx, row in enumerate(rows):
        ws = sheets[idx // ROWS_PER_SHEET]
        row_idx = FIRST_DATA_ROW + (idx % ROWS_PER_SHEET)
        _write_row(ws, row_idx, row)

    buf = io.BytesIO()
    wb.save(buf)
    result = buf.getvalue()
    _verify_corporate(result, rows)
    return result

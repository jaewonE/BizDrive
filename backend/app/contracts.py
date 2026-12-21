"""작업 A~F가 함께 쓰는 내부 약속. 바꾸려면 메인 에이전트에게 먼저 요청한다.

함수 위치:
  app.analysis.odometer.analyze_odometer(image, ctx) -> OdometerResult      (B)
  app.analysis.receipt.analyze_receipt(image, ctx) -> ReceiptResult         (B)
  app.excel.corporate.corporate_log(template, vehicle, rows) -> bytes       (C)
  app.excel.personal.personal_expense(template, employee, month, rows) -> bytes (C)
  app.worker.run(job_id) / uploaded(key, size)                              (A)
"""
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Literal

Engine = Literal["CPU_OCR", "VLM", "TEXTRACT"]
Outcome = Literal["ACCEPTED", "ESCALATED", "REJECTED", "ERROR"]
ReadStatus = Literal["RECOGNIZED", "NEEDS_CHECK"]
CheckReason = Literal[
    "ENGINES_DISAGREE", "WEAK_EVIDENCE", "UNREADABLE", "VLM_DISABLED", "LIMIT_REACHED", "SYSTEM_ERROR"
]


@dataclass(frozen=True)
class Attempt:
    engine: Engine
    model: str
    outcome: Outcome
    latency_ms: int
    reason: str | None = None
    value_km: int | None = None
    raw: dict[str, Any] = field(default_factory=dict)  # 이미지 바이트와 키는 넣지 않는다
    cost_usd: float = 0.0


@dataclass(frozen=True)
class AnalysisContext:
    vlm_allowed: Callable[[], bool]  # LLM을 부르기 직전마다(재시도 포함) 호출. True면 하루 한도를 1 쓴 것이다
    previous_odo_km: int | None = None
    max_distance_km: int = 1000


@dataclass(frozen=True)
class OdometerResult:
    status: ReadStatus
    value_km: int | None  # 최초 AI값. 못 읽으면 None, 0은 절대 넣지 않는다
    engine: Engine | None
    check_reason: CheckReason | None
    captured_at: datetime | None  # EXIF. 시간대가 없으면 Asia/Seoul로 본다
    attempts: list[Attempt]
    crop: bytes | None = None  # 주행거리 숫자 부분만 자른 JPEG. 위치를 모르면 None


@dataclass(frozen=True)
class ReceiptResult:
    status: ReadStatus
    liters: float | None
    amount: int | None
    card_last4: str | None
    check_reason: CheckReason | None
    attempts: list[Attempt]


@dataclass(frozen=True)
class ExcelRefuel:
    liters: float | None
    amount: int | None
    card_type: Literal["CORPORATE", "PERSONAL"] | None


@dataclass(frozen=True)
class CorporateRow:  # 시각은 Asia/Seoul로 바꿔서 넘긴다
    started_at: datetime
    ended_at: datetime | None
    department: str
    name: str
    departure_odo_km: int | None
    arrival_odo_km: int | None
    distance_km: int | None
    destinations: list[str]  # 경유지 + 목적지
    refuels: list[ExcelRefuel]


@dataclass(frozen=True)
class PersonalRow:
    day: date
    account_title: str
    work_type: str | None
    client_name: str | None
    origin: str | None
    waypoints: list[str]
    destination: str | None
    distance_km: int | None
    fuel_cost: int | None
    toll: int | None
    parking: int | None
    per_diem: int | None
    holiday_work: int | None
    etc_amount: int | None
    project_name: str | None
    note: str | None


@dataclass(frozen=True)
class ExcelVehicle:
    plate_no: str
    model: str


@dataclass(frozen=True)
class ExcelEmployee:
    name: str
    department: str


class TooManyRows(ValueError):
    """법인 500건, 개인 111건을 넘음. API는 422 TOO_MANY_ROWS로 바꾼다."""

# BizDrive 작업 규칙

계기판 사진으로 법인·개인차량 운행을 기록하고 예약·엑셀까지 처리하는 해커톤 프로젝트다. 제출 마감은 2026-12-19 16:20이다. **시스템 완성이 OCR 정확도보다 우선이다.**

## 먼저 읽기
1. `docs/design/01-system-design.md` (설계) · `docs/design/02-work-plan.md` (작업 분할, 통합 시험)
2. `contracts/openapi.yaml` (API 계약) · `backend/db/schema.sql` · `backend/app/contracts.py` (내부 약속)
3. 화면 작업이면 `docs/02-design-guide.md` (색, 치수, 부품 규칙. 구속력 있음)

## 규칙
- 지시에 적힌 **소유 파일만** 고친다. 다른 작업자가 같은 폴더에서 동시에 일한다. 남의 파일이 깨져 보여도 고치지 말고 보고한다.
- `contracts/`, `schema.sql`, `contracts.py`, `ports.py`, `main.py`, `deps.py`를 바꿔야 하면 멈추고 메인에게 `hc send`로 요청한다.
- git commit·push, 브랜치 변경을 하지 않는다. 메인이 한다.
- `.env`의 내용을 출력하거나 복사하지 않는다. 키, 사진, 양식 원본, 실제 이름·거래처를 코드·시험·로그에 넣지 않는다. 양식 원본은 `private/`에만 둔다.
- 화면 문구와 오류 문구는 짧은 한국어. 이모지를 쓰지 않는다.
- 주석은 코드로 알 수 없는 이유만 적는다. 쓰지 않는 코드, 추측으로 만든 옵션을 남기지 않는다.
- 파일로 된 보고서(REPORT.md, REVIEW.md)를 만들지 않는다. 끝나면 `hc send <메인 주소>`로 10줄 이내로 보고한다: 완료한 것, 실행한 시험과 결과, 남은 문제.

## 백엔드
- Python 3.12, `cd backend && uv run …`. 일반 `def` 라우터 + psycopg 원시 SQL. ORM을 쓰지 않는다.
- `app/api/<이름>.py`에 `router`를 두면 자동으로 등록된다. SQL은 `app/store/<이름>.py`에 둔다.
- 오류는 `app.errors.ApiError`, 인증은 `app.api.deps`의 `CurrentUser`·`AdminUser`, 변경 로그는 `app.store.audit.record`.
- 시험용 DB는 작업마다 따로 만든다: `scripts/dev_db.sh create bizdrive_<작업>` 후 `DATABASE_URL=postgresql://bizdrive@localhost:55432/bizdrive_<작업> uv run pytest tests/test_<작업>*.py`. 공용 DB `bizdrive`를 reset하지 않는다.
- 끝나기 전에 `uv run ruff check`와 자기 시험을 통과시킨다.

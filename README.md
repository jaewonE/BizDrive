# BizDrive

계기판 사진만 찍으면 법인·개인차량의 운행 기록이 남고, 관리자가 확인해 회사 엑셀 양식으로 내려받는 서비스입니다. 법인차량 예약, 정비, 운영 현황도 함께 관리합니다.

- **웹**: https://jaewone.github.io/BizDrive/ (로그인 없이 역할과 이름만 고릅니다)
- **앱**: [Releases](https://github.com/jaewonE/BizDrive/releases)의 Android APK. iOS는 소스로 빌드합니다

조직도, 프로젝트, 법인차량, 비용 계정은 해커톤 ERP API에서 가져옵니다. 저장소에는 실제 데이터를 넣지 않으며, 시험은 가상 데이터만 씁니다.

## 동작 방식

1. 출발 사진을 찍으면 운행이 바로 저장됩니다. 출발지와 목적지는 그다음에 입력합니다.
2. 입력하는 동안 서버가 누적 주행거리(ODO)를 읽습니다. CPU OCR로 먼저 읽고, 모호한 사진만 OpenAI 모델로 다시 읽습니다.
3. 도착 사진을 찍으면 거리가 계산됩니다. 거리 역전, 중복 사진, 직전 기록과의 차이를 자동으로 알려 줍니다.
4. 관리자는 사진, 최초 AI 인식값, 최종값을 나란히 보고 확인한 뒤 엑셀로 내려받습니다.

읽지 못한 값은 0이 아니라 '확인 필요'로 두며, 최초 AI 인식값은 나중에 고쳐도 그대로 남습니다.

## 구성

| 폴더 | 내용 |
|---|---|
| `contracts/openapi.yaml` | 앱·웹·서버가 함께 쓰는 API 계약 |
| `backend/` | FastAPI, 판독 파이프라인, 엑셀 생성 (AWS Lambda) |
| `web/` | React, TypeScript, Tailwind CSS (GitHub Pages) |
| `mobile/` | Flutter (Android, iOS) |
| `infra/` | API Gateway, Lambda, SQS, S3, Aurora PostgreSQL Serverless 배포 |
| `mcp/` | 로컬 LLM에서 예약과 기록을 다루는 선택 기능 |
| `docs/design/` | 설계서, 작업 계획, 검토 기록 |

## 로컬 실행

필요한 것: [uv](https://docs.astral.sh/uv/), Node.js 22 이상, PostgreSQL 17, Flutter 3.50

```bash
cp .env.example .env            # OPENAI_API_KEY가 없으면 VLM_ENABLED=false로 바꿉니다

cd backend
uv sync --extra analysis
scripts/dev_db.sh start && uv run python -m app.sync
uv run uvicorn app.main:app --port 8000

cd ../web && npm ci && npm run dev
cd ../mobile && flutter run --dart-define=API_URL=http://localhost:8000
```

엑셀을 받으려면 양식 파일이 필요합니다. 양식은 회사 자료라 저장소에 없으며, `private/templates/`에 원본을 두고 `backend/scripts/make_public_templates.py`를 실행하면 거래처와 작성자 이름을 지운 양식이 만들어집니다.

ERP 주소(`ERP_API_URL`)와 키(`ERP_API_KEY`)를 `.env`에 넣으면 실제 ERP에서 가져오고, 비워 두면 가상 데이터를 주는 임시 REST 서버(`backend/app/external_mock`)로 동작합니다.

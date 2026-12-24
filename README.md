# BizDrive

계기판 사진만 찍으면 법인·개인차량의 운행 기록이 남고, 관리자가 확인해 회사 엑셀 양식으로 내려받는 서비스입니다. 법인차량 예약, 정비, 운영 현황도 함께 관리합니다.

> **운영을 종료했습니다 (2026-12-24).** AWS 서버를 삭제해 웹 주소는 더 이상 열리지 않습니다. [GitHub Releases](https://github.com/jaewonE/BizDrive/releases/latest)의 Android 앱도 이 서버에 연결하므로 동작하지 않습니다. 다시 운영하려면 아래 배포 절차로 서버를 만들고 새 주소로 앱을 빌드해야 합니다.

## 동작 방식

1. 출발 사진을 찍으면 운행이 바로 저장됩니다. 출발지와 목적지는 그다음에 입력합니다.
2. CPU OCR로 누적 주행거리(ODO)를 먼저 읽고, 모호한 사진만 OpenAI `gpt-6.1-terra`로 다시 읽습니다. 주유 영수증도 같은 방식으로 읽습니다.
3. 도착 사진을 찍으면 거리가 계산됩니다. 거리 역전, 중복 사진, 직전 기록과의 차이를 알려 줍니다.
4. 관리자는 사진, 최초 AI 인식값, 최종값을 확인하고 엑셀로 내려받습니다.

읽지 못한 값은 '확인 필요'로 두며, 최초 AI 인식값은 나중에 고쳐도 그대로 남습니다.

## 구성

```text
브라우저 · Android 앱
        |  HTTPS
AWS EC2 (Docker Compose)
  Caddy (HTTPS 인증서 자동 발급)
    |
  FastAPI (웹 화면 포함) ── OCR 분석
    |        |                 |
 PostgreSQL  사진·양식    OpenAI gpt-6.1-terra (2차 판독)
```

## 모바일 앱

**Android만 배포합니다.** GitHub Releases에서 APK를 내려받아 설치합니다. 처음 설치할 때 출처를 알 수 없는 앱 설치를 허용해야 합니다.

iOS 앱은 배포하지 않습니다. Apple 개발자 프로그램 인증서 없이 iPhone에 설치하려면 기기마다 Mac에 케이블로 연결해 Xcode로 설치해야 하기 때문입니다. iPhone 사용자는 웹 화면을 사용합니다. 코드는 `mobile/`에 함께 있어 직접 빌드할 수는 있습니다.

## 배포 (AWS EC2)

Ubuntu 24.04 인스턴스에 `deploy/ec2-user-data.sh`를 사용자 데이터로 넣어 만들고, 보안 그룹에서 22, 80, 443 포트를 엽니다. 탄력적 IP를 붙인 뒤 Mac에서 실행합니다.

```bash
SSH_KEY=~/.ssh/<키>.pem deploy/deploy.sh ubuntu@<탄력적 IP> <IP의 점을 대시로 바꾼 주소>.sslip.io
```

- 엑셀 양식 원본(`corporate-log.xlsx`, `personal-expense.xlsx`)은 저장소에 없습니다. `private/templates/`에 두면 배포할 때 서버로 복사합니다.
- 처음 실행할 때 서버에 `deploy/.env`를 만듭니다. 로컬 `.env`의 키를 옮기고, DB 비밀번호와 JWT 비밀값은 새로 만듭니다.
- 도메인이 없으므로 IP를 담은 `sslip.io` 주소를 씁니다. Caddy가 이 주소로 HTTPS 인증서를 받습니다.
- 사진과 DB는 Docker 볼륨(`appdata`, `pgdata`)에 남습니다. 다시 배포해도 지워지지 않습니다.

APK는 서버 주소를 넣어 빌드하고 GitHub Releases에 올립니다.

```bash
cd mobile
flutter build apk --release --target-platform android-arm64 --dart-define=API_URL=https://<사이트 주소>
```

## 환경 설정

`.env.example`을 `.env`로 복사해 채웁니다.

- `LLM_BASE_URL`, `LLM_API_KEY`: 2차 판독에 쓰는 OpenAI 호환 주소와 키. 비어 있으면 2차 판독을 끄고, OCR로 읽지 못한 값은 직접 입력합니다.
- `VLM_MODEL`, `VLM_REASONING_EFFORT`: 기본값은 `gpt-6.1-terra`, `medium`입니다. `VLM_ENABLED=false`로 끌 수 있습니다.
- `KAKAO_REST_API_KEY`: 비어 있으면 지도 거리 비교 기능만 꺼집니다.
- `ERP_API_URL`, `ERP_API_KEY`: 조직도, 프로젝트, 법인차량, 비용 계정을 가져옵니다. 주소를 비워 두면 가상 데이터를 사용합니다.

## 로컬 개발

Mac에 uv, Node.js, PostgreSQL 17을 설치하고 `./serve.sh`를 실행합니다. 웹 변경을 반영하려면 `./serve.sh --build`를 실행합니다.

- 백엔드 시험: `cd backend && uv run pytest`
- 앱 시험: `cd mobile && flutter test`
- 웹 린트와 빌드: `cd web && npm ci && npm run lint && npm run build`

역할과 이름만 선택하는 시연용 서비스입니다. 다시 배포하면 주소를 아는 사람은 기록과 사진을 볼 수 있습니다.

# 작업 계획

설계는 [01-system-design.md](01-system-design.md), 계약은 [openapi.yaml](openapi.yaml)과 [schema.sql](schema.sql)이 기준이다.

## 1. 사용자가 할 일

### 지금 (개발과 병행)

| # | 할 일 | 방법 | 못 하면 |
|---|---|---|---|
| U1 | ~~AWS 로그인~~ **완료** | 서울 리전 확인. 지금은 root 계정이므로 행사 뒤 IAM 사용자로 바꾼다 | — |
| U2 | ~~Android SDK 설치~~ **완료** | Gemini Helium High가 설치. API 36, 빌드 도구 36.0.0, NDK 28.2. `flutter doctor` 통과, 빈 앱 APK 빌드 성공 | — |
| U3 | ~~OpenAI 키 저장~~ **완료** | `.env`에 저장, terra 사용 확인. 대화에 노출됐으므로 행사 뒤 폐기하고 새로 발급 | — |
| U4 | Docker Desktop 실행 | 앱 실행 | `analyzer` 컨테이너를 만들 수 없음 |
| U5 | 카톡방 공지 확인 | 법인차량 목록, 프로젝트 API, 조직도 API 명세, 기획안 PPT | 시드 데이터로 진행 |
| U6 | **운영진에게 두 가지 확인** | ① 제공 사진을 OpenAI로 보내도 되는가 ② 제공 사진이 로그인 없는 서비스 화면에 보여도 되는가 | ① `VLM_ENABLED=false`로 시연 ② 공개 서비스에는 다른 사진을 쓰고 제공 사진은 로컬에서 시연 |
| U8 | 시험용 Aurora 생성 승인 | 메인 에이전트에게 답변 | 배포 방식을 정할 수 없음 |
| U9 | Lambda 동시 실행 한도 상향 신청 | Service Quotas → Lambda → Concurrent executions (현재 10) | 동시 사용자가 많으면 API가 잠시 거절될 수 있음 |
| U7 | iPhone 준비 | 아래 순서 | iOS 시연 불가. Android로 시연 |

```bash
# U7. CocoaPods 갱신
brew upgrade cocoapods || brew install cocoapods
```

U7 순서:
1. Xcode → Settings → Accounts에 Apple ID를 추가한다.
2. iPhone을 케이블로 연결하고 '신뢰'를 누른다.
3. iPhone 설정 → 개인정보 보호 및 보안 → 개발자 모드를 켜고 재시동한다.
4. 첫 설치 뒤 설정 → 일반 → VPN 및 기기 관리에서 개발자를 신뢰한다.

무료 Apple ID 앱은 7일 뒤 만료된다. iOS 시뮬레이터는 설치하지 않는다. 디스크 여유가 12GB이고 시연은 실제 iPhone으로 한다. 분석용 Docker 이미지를 만들기 전에 여유를 5GB 이상 남긴다.

### 정해진 시각

| 시각 | 할 일 |
|---|---|
| 15:00 멘토링 | 직전 도착과 다음 출발 ODO가 다를 때의 기준, 유류비를 입력값으로만 정산해도 되는지 질문 |
| 16:00 | 평가용 사진을 받아 일괄 등록 |
| 16:20 전 | 서비스 주소, 저장소, 발표 자료, 설명 제출 |

### 배포 전에 결정

- GitHub 저장소를 **공개로 만들어도 되는지** 확인한다. 코드 링크를 제출해야 하고, 무료 요금제의 GitHub Pages는 공개 저장소에서만 된다. 공개 전에 `private/`와 키가 없는지 검사한다.

### 이미 끝낸 준비

- Android 빌드가 JDK 17을 쓰도록 `flutter config --jdk-dir`을 설정했다(Android Studio에 든 JRE 11이 먼저 잡히는 문제).
- Flutter 3.10.5 → **3.50.3** 업그레이드. 되돌리려면 `cd ~/Library/flutter && git checkout 3.10.5`
- 제공 사진 13장으로 CPU OCR 실험, 게이트 반례 9개 시험
- 스키마를 PostgreSQL 17에 적용해 제약과 동시 호출 한도 확인, OpenAPI 형식 검사, 화면과 API 38개 대조(3회차 검토)

## 2. 병렬 작업 분할

계약을 고정했으므로 0단계 뒤로는 서로 기다리지 않는다. 폴더가 겹치지 않아 충돌도 없다.

```mermaid
flowchart LR
  P0[0단계<br/>뼈대 · 계약 · 시드] --> A[A 백엔드 핵심]
  P0 --> B[B 판독]
  P0 --> C[C 엑셀]
  P0 --> D[D 웹]
  P0 --> E[E 모바일]
  P0 --> F[F 인프라]
  A & B & C & D & E & F --> I[통합 · 배포]
  I --> Q[평가 연습]
```

| 작업 | 소유 폴더 | 혼자 진행하는 방법 | 완료 기준 |
|---|---|---|---|
| **0. 뼈대** | 루트, `contracts/`, `backend/app/ports.py`, `adapters/local/`, 시드 | — | `uv run` 서버 기동, 시드 조회, 모의 서버 기동 |
| **A. 백엔드 핵심** | `backend/app/api`, `domain`, `store` | 로컬 PostgreSQL, 가짜 판독·엑셀 함수 | 모든 라우터, 동시 예약 20건 중 1건만 성공, 보관과 예약 동시 요청, 재촬영과 판독 완료 순서 바꾸기, 직원 토큰으로 관리자 API 403 |
| **B. 판독** | `backend/app/analysis`(게이트 포함), `eval/` | 사진 13장, 가짜 terra 응답, TRODO 20장 | 제공 사진 9장 이상 채택, 조용한 오류 0. TRODO 결과를 따로 보고. `ocr_gate.py`의 반례 9개를 회귀 시험으로 옮김 |
| **C. 엑셀** | `backend/app/excel` | 고정 입력 | 두 양식 출력, 다시 열어 합계 일치, 드롭다운 4개와 바닥글 로고 유지, J열 수식 전부 제거, 실명과 실제 거래처 없음. 공개용 양식을 만드는 스크립트 포함 |
| **D. 웹** | `web/` | Prism 모의 서버 | 8장의 웹 화면 전부, 빈 상태·오류·로딩 포함 |
| **E. 모바일** | `mobile/` | Prism 모의 서버 | 8장의 모바일 화면 전부, 비행기 모드에서 찍고 다시 연결하면 전송 |
| **F. 인프라** | `infra/`, `backend/app/adapters/aws/`, `.github/workflows/` | SAM 검증, 빈 함수 배포 | `/v1/health` 응답, Pages에서 올린 사진이 analyzer를 실행, 덮어쓰기 PUT 거절, 공개용 양식 두 개를 `templates/`에 올림 |

### 백엔드 내부 약속

0단계에서 아래 함수 모양과 예시 JSON을 `backend/app/contracts.py`에 고정한다. 각 작업은 상대 쪽을 가짜로 두고 같은 예시로 시험한다.

| 경계 | 제공 | 사용 | 모양 |
|---|---|---|---|
| 판독 | B | A | `analyze_odometer(image: bytes, ctx: {previous_odo_km, max_distance_km, vlm_allowed()}) -> {value_km, engine, status, check_reason, captured_at, attempts[]}`. DB를 모른다 |
| 영수증 | B | A | `analyze_receipt(image: bytes, ctx: {vlm_allowed()}) -> {liters, amount, card_last4, status, check_reason, attempts[]}` |
| 한도 | A | B | `ctx.vlm_allowed() -> bool`. terra를 부를 때마다(재시도 포함) 호출하며 하루 한도를 1 올린다. 빈 테이블, 잔여 1회, 동시 요청을 시험한다 |
| 결과 저장 | A | — | `store.complete_job(job_id, run_token, result)`. 운행 행 잠금, 현재 사진 확인, 경고 재계산 포함. **최초 판정과 최종값은 `kind=INITIAL`일 때만** 쓰고, 재분석은 작업·시도·`result_km`만 남긴다. 0은 저장 전에 null로 바꾼다 |
| 엑셀 | C | A | `corporate_log(template: bytes, vehicle, rows) -> bytes`, `personal_expense(template: bytes, employee, month, rows) -> bytes`. A가 `Storage.get`으로 양식을 읽어 넘긴다. C는 파일 경로를 직접 열지 않는다 |
| 저장소·큐 | 0단계(로컬), F(AWS) | A | `Storage.presign_put/presign_get/head/get`, `Queue.send(job_id)` |
| 작업 진입점 | A | F | `worker.handler(event)`. S3 알림, `job_id`, DLQ를 구분 |

- 모의 서버: `npx @stoplight/prism-cli mock contracts/openapi.yaml -p 4010`
- 웹 타입은 `openapi-typescript`로 만든다. 모바일 모델은 계약을 보고 손으로 쓴다.
- **계약을 바꾸려면** 해당 작업이 멈추고 메인에 요청한다. 메인이 `openapi.yaml`을 고친 뒤 모두에게 알린다.
- 선택 기능 세 가지(주유 AI, 정비, 운영 현황)도 **확정 범위**다. 각 작업은 필수 흐름이 이어지는 즉시 최소 동작을 만든다. 주유 AI(A·B·E), 정비와 현황(A·D).
- MCP와 카카오는 통합이 끝난 뒤 시작한다.
- 같은 DB 함수를 여러 작업이 고치지 않도록 SQL은 A의 `store`에만 둔다.
- 작업은 Herdr의 `sonnet` template으로 열고, 작업마다 소유 폴더와 완료 기준을 지시에 넣는다.

### F를 가장 먼저 확인하는 이유

Aurora express는 서울 리전에서 접속, 스키마, 배제 제약까지 확인해 그대로 쓴다.

## 3. 마감 기준

작업 시간 추정이 아니라 대회 일정에서 거꾸로 잡은 한계선이다.

| 한계선 | 상태 | 못 지키면 |
|---|---|---|
| 14:00 | 로컬에서 출발 → 도착 → 확인 → 엑셀이 이어짐. 이때부터 선택 기능 병행 | 화면 다듬기를 미룸 |
| 14:50 | AWS에 첫 배포, 실제 사진 1쌍 처리 | 멘토링 뒤 배포에만 집중 |
| 15:40 | 필수 기능과 선택 기능 세 가지의 최소 동작 완료, 기능 추가 중단 | 끝나지 않은 항목을 사용자에게 알리고 제출 범위를 정함 |
| 15:40~16:00 | 제공 사진 13장을 출발로 등록, 일괄 등록 연습, DB 최소 용량 0.5로 변경, 제출 링크를 로그아웃한 브라우저에서 확인 | — |
| 16:00~16:15 | 평가 사진 등록, 결과 확인, 제출 | 일괄 등록이 안 되면 앱에서 한 쌍씩 |

MCP, 카카오, 비용 비교 도표 화면은 제출 뒤로 둔다. 도표는 설계서 5장의 표로 발표한다.

## 4. 통합 시험

| # | 시나리오 | 기대 결과 |
|---|---|---|
| 1 | 1번 사진으로 출발, 앱을 바로 종료 | 운행이 남고 30,357로 판독, 홈에 '이어서 입력' |
| 2 | 11번 사진 | 1차에서 채택하지 않고 terra 또는 '확인 필요' |
| 3 | 13번과 14번 사진 | `PHOTO_DUPLICATE` |
| 4 | 출발 25,214, 도착 25,086 | `ODO_REGRESSION`, 거리 빈 칸, 확인 불가. 값을 고치면 확인 가능 |
| 5 | 판독 중에 직접 입력 | 최종값은 직접 입력값, 최초 AI값도 남음 |
| 6 | 두 화면에서 같은 시간 예약 | 하나는 409, 예약자와 빈 차량 표시 |
| 7 | terra 끄기 | 1차 채택 사진은 정상, 나머지는 직접 입력 |
| 8 | 법인 28건, 개인 72건 출력 | 시트 추가, 행 확장, 합계 일치 |
| 9 | 유류비 24,320 + 통행료 5,000 | 행 합계 29,320, J열에 수식 없음 |
| 10 | 교체 이력 등록 | 경과 거리 0, 차량 ODO 그대로 |
| 11 | 사진 전송을 막고 ODO와 목적지만 입력 | 저장되지만 확인 불가, '사진 전송 대기' |
| 12 | A 판독 중 B로 재촬영, A가 나중에 끝남 | 최종값은 B, A의 AI값도 남음 |
| 13 | 같은 분석 메시지 두 번, 성공 뒤 DLQ 도착 | 결과 그대로, terra 추가 호출 없음 |
| 14 | 확인한 기록에 오래된 경비 전송 | 409, 금액 그대로 |
| 15 | 재촬영 등록 뒤 5분 지나 같은 요청 재전송 | 새 주소를 받고 version은 그대로 |
| 16 | 앱이 오프라인인 동안 웹에서 차량 변경 | 도착 등록이 409, 사진은 기기에 남고 비교 화면 표시 |
| 17 | 도착 일시 지우기 | 422 |
| 18 | 도착 요청(3→4) 응답 유실 → 웹이 5로 수정 → 앱 재시도 | 사진은 전송, 대기 중이던 목적지는 덮어쓰지 않고 비교 화면 |
| 19 | 판독이 끝난 영수증을 삭제 | 성공. 엑셀과 주유 합계에서 빠지고 판독 로그는 남음 |
| 20 | 못 읽은 사진을 관리자가 재분석해 값이 나옴 | 제안만 표시, 거리와 엑셀은 그대로. 수락하면 반영 |
| 21 | 주기 없이 교체 이력 등록, 주기만 있는 차량 삭제 | 등록 성공(`NOT_SET`), 차량은 보관 처리 |

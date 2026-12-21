# 계기판 판독 AI 참고 자료

## 1. 문제

계기판에는 ODO 말고도 TRIP A/B, 주행 가능 거리, 속도, 시각, 외기 온도, 평균 연비가 함께 나온다. 흔한 실패 원인은 다음과 같다.

- 다른 숫자를 ODO로 읽음
- 저조도, 유리 반사, 흔들림, 기울기
- 아날로그 드럼 숫자가 반쯤 넘어간 상태, 7-세그먼트 번짐
- 한 자리만 틀려도 거리가 크게 어긋남

평가에는 **처음 보는 계기판**이 나오므로 특정 차종에 맞춘 위치 지정이나 규칙은 쓰지 않는다.

## 2. 접근 방식

| | A. 탐지 후 숫자 인식 | B. 멀티모달 모델(VLM) 한 번 호출 |
|---|---|---|
| 방식 | ODO 영역을 찾아 자르고 숫자 전용 인식 | 사진 전체와 JSON 스키마로 값 추출 |
| 장점 | 빠르고 호출 비용이 낮음 | 학습이 필요 없고 라벨 문맥을 읽음, 주유 영수증에도 재사용 |
| 단점 | 라벨링과 학습 필요, 새 계기판에 약할 수 있음 | 지연과 비용, 출력이 흔들릴 수 있음 |
| 이번 대회 | 시간 안에 완성하기 어려움 | **권장** |

### 권장 흐름

1. 방향을 바로잡고 긴 변을 줄인다. 원본은 따로 보관한다.
2. VLM에 스키마를 강제해 후보를 받는다.
3. 코드로 ODO를 고르고 형식과 범위를 검사한다.
4. 후보가 없거나 규칙에 걸리면 상위 모델로 한 번만 다시 시도한다.
5. 그래도 안 되면 '확인 필요'로 두고 직접 입력을 받는다.

```json
{
  "odometer_km": 48120,
  "trip_candidates": [312.4],
  "other_numbers": [{ "value": 420, "label": "주행 가능 거리" }],
  "unit": "km",
  "display_type": "digital",
  "evidence_label": "ODO",
  "readable": true,
  "reason": null
}
```

- 스키마는 얕게 만든다. 읽을 수 없으면 `odometer_km`은 `null`이다. 0이나 추정값을 넣지 않는다.
- 단순 JSON 모드는 형식이 깨질 수 있어 스키마 강제 출력을 쓴다. 형식이 맞아도 값은 틀릴 수 있으므로 검증은 따로 한다.

### ODO와 TRIP 구분 단서

1. `ODO`, `TOTAL`, `총주행거리` 라벨이 가까이 있는가
2. 소수점이 없는가 (TRIP은 보통 소수 첫째 자리까지 표시)
3. 직전 확정값보다 크거나 같고 가장 가까운가

3번은 보조로만 쓴다. 첫 운행에는 직전 값이 없고, 직전 값이 틀렸으면 오류가 이어진다. **최초 AI 인식값으로 정확도를 심사**하므로, 직전 값으로 보정했다면 모델이 읽은 원래 값도 남긴다.

## 3. 모델 후보

| 구분 | 후보 | 비고 |
|---|---|---|
| 상용 API | 운영진이 승인한 VLM의 경량·상위 모델 | 조사 자료는 Gemini 2.5 Flash 계열과 GPT-4.1-mini를 들었지만 지원 종료가 진행 중이라고 함께 적었다. **현재 쓸 수 있는 모델을 먼저 확인한다** |
| 공개 VLM | Qwen3-VL 4B/8B, Qwen2.5-VL-7B | Qwen3-VL-8B와 Qwen2.5-VL-7B는 Apache 2.0. 자체 서빙이 필요 |
| 탐지 (방식 A) | RF-DETR Nano~Large | Apache 2.0. Ultralytics YOLO는 AGPL-3.0이라 주의 |
| 숫자 인식 (방식 A) | PaddleOCR, EasyOCR | Apache 2.0, 허용 문자를 숫자로 제한. PARSeq는 가중치 라이선스 확인 필요 |

파인튜닝은 이번 대회 범위에서 제외한다. 나중에 필요하면 Unsloth나 LLaMA-Factory로 LoRA 학습을 검토한다.

참고 구현: [odometer-mileage-extraction](https://github.com/umutkavakli/odometer-mileage-extraction) (TRODO 기반, 분류 → 영역 탐지 → 숫자만 허용하는 OCR)

## 4. 공개 데이터셋

| 데이터셋 | 규모 | 쓸모 | 라이선스 |
|---|---|---|---|
| [TRODO](https://doi.org/10.17632/6y8m379mkt.1) | 계기판 2,389장 | **1순위.** 주행거리 정답(`groundtruth.json`), 아날로그·디지털 구분, 영역 좌표 포함 | CC BY 4.0 |
| [Odometer Reading detection](https://universe.roboflow.com/odometer-dataset/odometer-reading-detection) | 2,337장 | 영역 탐지 학습 | CC BY 4.0 |
| [hendry64/odometer](https://huggingface.co/datasets/hendry64/odometer) | 38건 | 흐린 사진 포함, 규모가 작음 | 미확인 |
| [Car Dashboard](https://universe.roboflow.com/datacluster-labs-agryi/car-dashboard-ipzo7) | 공개 샘플 50장 | 계기판 유형 구분 | CC BY 4.0 (샘플) |
| [ReceiptBench](https://github.com/wwwT0ri/ReceiptBench) | 주유 영수증 132장 | 주유 영수증 추출(선택 기능), 영어 중심 | 미확인 |
| [Vehicle Maintenance Data](https://www.kaggle.com/datasets/chavindudulaj/vehicle-maintenance-data/data) | 합성 표 | 정비·현황 화면 예시 데이터 | 미확인 |

같은 차량의 출발·도착 사진 쌍과 한국 주유 영수증 공개 데이터셋은 조사에서 찾지 못했다. 한국 계기판의 판독 정확도를 비교한 독립 벤치마크도 없었다.

## 5. 평가 방법

1. 제공된 출발 사진 13장의 ODO를 사람이 읽어 정답 파일을 만든다.
2. TRODO에서 어둡거나 기울어진 사진 10~20장을 골라 '처음 보는 계기판' 시험용으로 쓴다.
3. 프롬프트나 모델을 바꿀 때마다 같은 스크립트로 다시 채점한다.

| 지표 | 정의 |
|---|---|
| 완전 일치율 | 최초 AI값이 정답과 모든 자리 일치 |
| TRIP 혼동 수 | TRIP이나 다른 숫자를 ODO로 고른 건수 |
| 조용한 오류 수 | 틀렸는데 '확인 필요'로 표시하지 않은 건수. **가장 중요** |
| 처리 시간 | 중앙값과 가장 느린 건 |
| 건당 비용 | 재시도 포함 |

13장은 프롬프트를 고치는 데도 쓰이므로 여기서 나온 정확도는 실제보다 높을 수 있다. 발표할 때 표본 수를 함께 밝힌다.

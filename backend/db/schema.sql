-- BizDrive DB 스키마 (PostgreSQL 16+)
-- 원칙: 사진 원본 / 최초 AI값 / 최종값을 따로 보관한다. 실패는 0이 아니라 NULL이다.
CREATE EXTENSION IF NOT EXISTS btree_gist;

CREATE TABLE employee (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  employee_no  text UNIQUE,
  name         text NOT NULL,
  department   text NOT NULL,
  active       boolean NOT NULL DEFAULT true,
  synced_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE project (
  id      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  code    text UNIQUE NOT NULL,
  name    text NOT NULL,
  active  boolean NOT NULL DEFAULT true
);

CREATE TABLE vehicle (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  kind        text NOT NULL CHECK (kind IN ('CORPORATE','PERSONAL')),
  plate_no    text NOT NULL,
  model       text NOT NULL,
  owner_id    uuid REFERENCES employee(id),
  status      text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE','ARCHIVED')),
  created_at  timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT chk_vehicle_owner CHECK ((kind = 'PERSONAL') = (owner_id IS NOT NULL))
);
CREATE UNIQUE INDEX uq_vehicle_corporate_plate ON vehicle (plate_no)
  WHERE kind = 'CORPORATE' AND status = 'ACTIVE';
CREATE UNIQUE INDEX uq_vehicle_personal_plate ON vehicle (owner_id, plate_no)
  WHERE kind = 'PERSONAL' AND status = 'ACTIVE';

CREATE TABLE reservation (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  vehicle_id     uuid NOT NULL REFERENCES vehicle(id),
  employee_id    uuid NOT NULL REFERENCES employee(id),
  starts_at      timestamptz NOT NULL,
  ends_at        timestamptz NOT NULL,
  purpose        text,
  status         text NOT NULL DEFAULT 'CONFIRMED' CHECK (status IN ('CONFIRMED','CANCELLED')),
  cancelled_by   uuid REFERENCES employee(id),
  cancel_reason  text,
  version        integer NOT NULL DEFAULT 1,
  created_at     timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT chk_reservation_period
    CHECK (isfinite(starts_at) AND isfinite(ends_at) AND starts_at < ends_at),
  CONSTRAINT excl_reservation_overlap EXCLUDE USING gist (
    vehicle_id WITH =, tstzrange(starts_at, ends_at, '[)') WITH &&
  ) WHERE (status = 'CONFIRMED')
);

CREATE TABLE trip (
  id                    uuid PRIMARY KEY,              -- 클라이언트가 만든 UUID(재전송 시 중복 생성 방지)
  vehicle_id            uuid NOT NULL REFERENCES vehicle(id),
  employee_id           uuid NOT NULL REFERENCES employee(id),
  department            text NOT NULL,                 -- 운행 당시 부서 사본
  project_id            uuid REFERENCES project(id),
  reservation_id        uuid REFERENCES reservation(id),
  status                text NOT NULL DEFAULT 'IN_PROGRESS'
                        CHECK (status IN ('IN_PROGRESS','COMPLETED','CANCELLED')),
  origin                text,
  waypoints             text[] NOT NULL DEFAULT '{}',
  destination           text,
  started_at            timestamptz NOT NULL,
  ended_at              timestamptz,
  document_no           text,
  departure_odo_km      integer CHECK (departure_odo_km > 0),
  departure_odo_source  text CHECK (departure_odo_source IN ('AI','EMPLOYEE','ADMIN')),
  arrival_odo_km        integer CHECK (arrival_odo_km > 0),
  arrival_odo_source    text CHECK (arrival_odo_source IN ('AI','EMPLOYEE','ADMIN')),
  distance_km           integer GENERATED ALWAYS AS (   -- 역전된 값은 거리로 치지 않는다(NULL)
                          CASE WHEN arrival_odo_km >= departure_odo_km
                               THEN arrival_odo_km - departure_odo_km END) STORED,
  review_status         text NOT NULL DEFAULT 'UNCONFIRMED'
                        CHECK (review_status IN ('UNCONFIRMED','CONFIRMED')),
  reviewed_by           uuid REFERENCES employee(id),
  reviewed_at           timestamptz,
  version               integer NOT NULL DEFAULT 1,    -- 사람이 고칠 때만 증가. AI 반영은 올리지 않는다
  created_at            timestamptz NOT NULL DEFAULT now(),
  updated_at            timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT chk_completed_has_end CHECK (status <> 'COMPLETED' OR ended_at IS NOT NULL),
  CONSTRAINT chk_dep_source CHECK ((departure_odo_km IS NULL) = (departure_odo_source IS NULL)),
  CONSTRAINT chk_arr_source CHECK ((arrival_odo_km IS NULL) = (arrival_odo_source IS NULL))
);
CREATE INDEX ix_trip_vehicle_time  ON trip (vehicle_id, started_at DESC);
CREATE INDEX ix_trip_employee_time ON trip (employee_id, started_at DESC);
CREATE INDEX ix_trip_review        ON trip (review_status, started_at DESC) WHERE status <> 'CANCELLED';

CREATE TABLE odometer_photo (
  id               uuid PRIMARY KEY,                   -- 클라이언트가 만든 UUID
  trip_id          uuid NOT NULL REFERENCES trip(id),
  phase            text NOT NULL CHECK (phase IN ('DEPARTURE','ARRIVAL')),
  is_current       boolean NOT NULL DEFAULT true,      -- 재촬영하면 이전 사진은 false로 남긴다
  object_key       text NOT NULL UNIQUE,
  content_type     text NOT NULL,
  size_bytes       integer NOT NULL CHECK (size_bytes > 0),
  sha256           text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),  -- 앱이 계산하고 S3가 업로드 때 대조
  captured_at      timestamptz,                        -- EXIF. NULL이면 '미확인'
  uploaded_at      timestamptz,                        -- S3 이벤트 또는 HEAD로 원본을 확인한 시각
  analysis_status  text NOT NULL DEFAULT 'AWAITING_UPLOAD'
                   CHECK (analysis_status IN ('AWAITING_UPLOAD','QUEUED','ANALYZING','RECOGNIZED','NEEDS_CHECK')),
  check_reason     text,
  ai_value_km      integer CHECK (ai_value_km > 0),    -- 최초 AI 인식값. 한 번 정해지면 불변
  ai_engine        text,
  ai_decided_at    timestamptz,                        -- 값이 NULL이어도 최초 판정 시각은 남긴다
  crop_key         text,                               -- 주행거리 부분만 자른 사진. 위치를 모르면 NULL
  created_at       timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_trip_vehicle_in_progress ON trip(vehicle_id) WHERE status = 'IN_PROGRESS';
CREATE UNIQUE INDEX uq_photo_current ON odometer_photo (trip_id, phase) WHERE is_current;
CREATE INDEX ix_photo_sha ON odometer_photo (sha256);

CREATE FUNCTION protect_first_ai_value() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.ai_decided_at IS NOT NULL AND
     (NEW.ai_value_km IS DISTINCT FROM OLD.ai_value_km
      OR NEW.ai_engine IS DISTINCT FROM OLD.ai_engine
      OR NEW.ai_decided_at IS DISTINCT FROM OLD.ai_decided_at) THEN
    RAISE EXCEPTION 'first AI value is immutable' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER trg_protect_first_ai_value BEFORE UPDATE ON odometer_photo
  FOR EACH ROW EXECUTE FUNCTION protect_first_ai_value();

CREATE TABLE expense (                                 -- 개인차량 정산 정보 (운행당 1건)
  trip_id        uuid PRIMARY KEY REFERENCES trip(id),
  account_title  text NOT NULL DEFAULT '여비교통비'
                 CHECK (account_title IN ('복리후생비','여비교통비','통신비','소모품비','지급수수료','교육훈련비','기타')),
  erp_account     text,                                -- ERP 비용 계정. account_title은 여기서 정해진다
  erp_sub_account text,
  work_type      text CHECK (work_type IN ('외근','국내출장','해외출장','본사')),
  client_name    text,
  fuel_cost      integer CHECK (fuel_cost >= 0),       -- 사용자 입력값. 계산하지 않는다
  toll           integer CHECK (toll >= 0),
  parking        integer CHECK (parking >= 0),
  per_diem       integer CHECK (per_diem >= 0),
  holiday_work   integer CHECK (holiday_work >= 0),
  etc_amount     integer CHECK (etc_amount >= 0),
  note           text
);

CREATE TABLE refuel (                                  -- 주유. 한 운행에 여러 건 가능
  id               uuid PRIMARY KEY,
  trip_id          uuid NOT NULL REFERENCES trip(id),
  liters           numeric(7,3) CHECK (liters > 0),
  amount           integer CHECK (amount >= 0),
  card_type        text CHECK (card_type IN ('CORPORATE','PERSONAL')),
  object_key       text UNIQUE,                        -- 영수증이 없으면 NULL
  content_type     text,
  size_bytes       integer,
  sha256           text,
  uploaded_at      timestamptz,
  analysis_status  text CHECK (analysis_status IN ('AWAITING_UPLOAD','QUEUED','ANALYZING','RECOGNIZED','NEEDS_CHECK')),
  check_reason     text,
  ai_liters        numeric(7,3),
  ai_amount        integer,
  ai_card_last4    text,
  ai_decided_at    timestamptz,
  deleted_at       timestamptz,                        -- 판독 로그가 참조하므로 행을 지우지 않는다. 조회·집계·출력은 NULL만 읽는다
  created_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_refuel_trip ON refuel (trip_id);

CREATE TABLE corporate_card (
  last4  text PRIMARY KEY CHECK (last4 ~ '^\d{4}$'),
  alias  text NOT NULL
);

-- 분석 작업. S3 이벤트·재발행·DLQ가 겹쳐도 한 번만 끝난다.
-- 선점: status=QUEUED 이거나 (RUNNING이고 lease_until 지남) 일 때만 run_token을 새로 넣는다.
-- 완료·실패 기록: run_token이 내 것이고 status=RUNNING일 때만 한다.
CREATE TABLE analysis_job (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  photo_id     uuid REFERENCES odometer_photo(id),
  refuel_id    uuid REFERENCES refuel(id),
  kind         text NOT NULL CHECK (kind IN ('INITIAL','REANALYZE')),
  status       text NOT NULL DEFAULT 'QUEUED' CHECK (status IN ('QUEUED','RUNNING','DONE','FAILED')),
  run_token    uuid,
  result_km    integer CHECK (result_km > 0),          -- 이 작업의 최종 판독값. suggested_km은 가장 최근 종결 작업의 값
  lease_until  timestamptz,
  created_at   timestamptz NOT NULL DEFAULT now(),
  finished_at  timestamptz,
  CONSTRAINT chk_job_target CHECK (num_nonnulls(photo_id, refuel_id) = 1)
);
CREATE UNIQUE INDEX uq_job_initial_photo  ON analysis_job (photo_id)  WHERE kind = 'INITIAL' AND photo_id IS NOT NULL;
CREATE UNIQUE INDEX uq_job_initial_refuel ON analysis_job (refuel_id) WHERE kind = 'INITIAL' AND refuel_id IS NOT NULL;

CREATE TABLE analysis_attempt (                        -- 판독 로그. 추가만 한다
  id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  job_id      uuid NOT NULL REFERENCES analysis_job(id),
  photo_id    uuid REFERENCES odometer_photo(id),
  refuel_id   uuid REFERENCES refuel(id),
  engine      text NOT NULL CHECK (engine IN ('CPU_OCR','VLM','TEXTRACT')),
  model       text NOT NULL,
  outcome     text NOT NULL CHECK (outcome IN ('ACCEPTED','ESCALATED','REJECTED','ERROR')),
  reason      text,
  value_km    integer,
  raw         jsonb NOT NULL DEFAULT '{}',
  latency_ms  integer NOT NULL,
  cost_usd    numeric(10,6) NOT NULL DEFAULT 0,
  created_at  timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT chk_attempt_target CHECK (num_nonnulls(photo_id, refuel_id) = 1)
);
CREATE INDEX ix_attempt_photo ON analysis_attempt (photo_id, id);

CREATE TABLE validation_issue (                        -- 지금 유효한 경고만 둔다. 해소되면 지우고 이력은 audit_log에 남긴다
  trip_id     uuid NOT NULL REFERENCES trip(id),
  code        text NOT NULL,
  severity    text NOT NULL CHECK (severity IN ('ERROR','WARNING','INFO')),
  details     jsonb NOT NULL DEFAULT '{}',
  updated_at  timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (trip_id, code)
);

CREATE TABLE route_estimate (            -- 카카오 지도 거리. 주소가 바뀌면 route_key가 달라져 다시 구한다
  trip_id            uuid PRIMARY KEY REFERENCES trip(id),
  route_key          text NOT NULL,
  status             text NOT NULL CHECK (status IN ('PENDING','OK','FAILED')),
  route_km           numeric(7,1) CHECK (route_km >= 0),
  origin_label       text,
  destination_label  text,
  message            text,
  updated_at         timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE maintenance_item (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  vehicle_id   uuid NOT NULL REFERENCES vehicle(id),
  kind         text NOT NULL CHECK (kind IN ('ENGINE_OIL','AIR_CLEANER','CABIN_FILTER','BRAKE_OIL','TIRE')),
  interval_km  integer CHECK (interval_km > 0),        -- 차량에 직접 정한 주기. NULL이면 차종 정책의 주기를 따른다
  UNIQUE (vehicle_id, kind)
);
CREATE TABLE maintenance_policy (                      -- 차종별로 관리할 소모품과 기본 주기
  model        text NOT NULL,
  kind         text NOT NULL CHECK (kind IN ('ENGINE_OIL','AIR_CLEANER','CABIN_FILTER','BRAKE_OIL','TIRE')),
  interval_km  integer NOT NULL CHECK (interval_km > 0),
  PRIMARY KEY (model, kind)
);
CREATE TABLE maintenance_record (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  item_id      uuid NOT NULL REFERENCES maintenance_item(id),
  replaced_on  date NOT NULL,
  odometer_km  integer NOT NULL CHECK (odometer_km >= 0),
  note         text,
  created_by   uuid REFERENCES employee(id),
  created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_maintenance_latest ON maintenance_record (item_id, replaced_on DESC, odometer_km DESC);

CREATE TABLE audit_log (                               -- 변경 로그. 추가만 한다
  id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  at          timestamptz NOT NULL DEFAULT now(),
  actor_type  text NOT NULL CHECK (actor_type IN ('EMPLOYEE','ADMIN','AI','SYSTEM','MCP')),
  actor_id    uuid,
  action      text NOT NULL,
  entity      text NOT NULL,
  entity_id   uuid NOT NULL,
  before      jsonb,
  after       jsonb
);
CREATE INDEX ix_audit_entity ON audit_log (entity, entity_id, id DESC);

CREATE TABLE app_setting (
  key         text PRIMARY KEY,
  value       jsonb NOT NULL,
  updated_at  timestamptz NOT NULL DEFAULT now()
);
INSERT INTO app_setting (key, value) VALUES
  ('max_distance_km_per_day', '1000'),
  ('fuel_unit_price', '190'),
  ('maintenance_due_soon_ratio', '0.9'),
  ('daily_vlm_call_limit', '300'),
  ('route_tolerance_km', '50');

-- 하루 한도. 그날 첫 호출에는 행이 없으므로 UPDATE가 아니라 아래 한 문장으로 호출권을 얻는다.
--   INSERT INTO daily_usage (day, engine, calls)
--   SELECT (now() AT TIME ZONE 'Asia/Seoul')::date, :engine, 1 WHERE :limit > 0
--   ON CONFLICT (day, engine) DO UPDATE SET calls = daily_usage.calls + 1 WHERE daily_usage.calls < :limit
--   RETURNING calls;   -- 행이 돌아오면 호출 가능, 없으면 한도 도달
CREATE TABLE daily_usage (
  day     date NOT NULL,
  engine  text NOT NULL,
  calls   integer NOT NULL DEFAULT 0,
  PRIMARY KEY (day, engine)
);

-- 차량의 현재 ODO는 저장하지 않고 가장 최근 최종값에서 구한다. 오인식을 고치면 바로 따라온다.
CREATE VIEW vehicle_current_odometer AS
SELECT DISTINCT ON (vehicle_id) vehicle_id, odo_km, observed_at
FROM (
  SELECT vehicle_id, departure_odo_km AS odo_km, started_at AS observed_at, 0 AS ord, created_at
    FROM trip WHERE status <> 'CANCELLED' AND departure_odo_km IS NOT NULL
  UNION ALL
  SELECT vehicle_id, arrival_odo_km, ended_at, 1, created_at
    FROM trip WHERE status <> 'CANCELLED' AND arrival_odo_km IS NOT NULL AND ended_at IS NOT NULL
) o
ORDER BY vehicle_id, observed_at DESC, ord DESC, created_at DESC;

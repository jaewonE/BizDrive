CREATE TABLE IF NOT EXISTS route_estimate (            -- 카카오 지도 거리. 주소가 바뀌면 route_key가 달라져 다시 구한다
  trip_id            uuid PRIMARY KEY REFERENCES trip(id),
  route_key          text NOT NULL,
  status             text NOT NULL CHECK (status IN ('PENDING','OK','FAILED')),
  route_km           numeric(7,1) CHECK (route_km >= 0),
  origin_label       text,
  destination_label  text,
  message            text,
  updated_at         timestamptz NOT NULL DEFAULT now()
);

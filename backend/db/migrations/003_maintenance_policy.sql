ALTER TABLE maintenance_item DROP CONSTRAINT IF EXISTS maintenance_item_kind_check;
ALTER TABLE maintenance_item ADD CONSTRAINT maintenance_item_kind_check
  CHECK (kind IN ('ENGINE_OIL','AIR_CLEANER','CABIN_FILTER','BRAKE_OIL','TIRE'));
CREATE TABLE IF NOT EXISTS maintenance_policy (
  model        text NOT NULL,
  kind         text NOT NULL CHECK (kind IN ('ENGINE_OIL','AIR_CLEANER','CABIN_FILTER','BRAKE_OIL','TIRE')),
  interval_km  integer NOT NULL CHECK (interval_km > 0),
  PRIMARY KEY (model, kind)
);

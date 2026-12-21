INSERT INTO app_setting (key, value) VALUES ('route_tolerance_km', '50') ON CONFLICT (key) DO NOTHING;

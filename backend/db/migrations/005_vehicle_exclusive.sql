CREATE UNIQUE INDEX IF NOT EXISTS uq_trip_vehicle_in_progress ON trip(vehicle_id) WHERE status = 'IN_PROGRESS';

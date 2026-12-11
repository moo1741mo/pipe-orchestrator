ALTER TABLE attempt DROP COLUMN IF EXISTS wait_outcome;
ALTER TABLE attempt DROP COLUMN IF EXISTS waited_seconds;
ALTER TABLE attempt DROP COLUMN IF EXISTS provider_service_tier;
DROP TABLE IF EXISTS provider_window;

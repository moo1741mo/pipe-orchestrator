ALTER TABLE quota_state DROP CONSTRAINT IF EXISTS quota_state_open_names_its_time;
ALTER TABLE quota_state DROP COLUMN IF EXISTS last_failure_at;
ALTER TABLE quota_state DROP COLUMN IF EXISTS consecutive_failures;

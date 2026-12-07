ALTER TABLE quota_state DROP CONSTRAINT IF EXISTS quota_state_never_over_limit;
ALTER TABLE quota_state DROP COLUMN IF EXISTS reserved;
DROP TABLE IF EXISTS quota_tolerance CASCADE;

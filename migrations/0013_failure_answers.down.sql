ALTER TABLE attempt DROP CONSTRAINT IF EXISTS attempt_retry_count_non_negative;
ALTER TABLE attempt DROP COLUMN IF EXISTS retry_count;
ALTER TABLE stage DROP COLUMN IF EXISTS waiting_reason;
ALTER TABLE stage DROP COLUMN IF EXISTS next_attempt_at;

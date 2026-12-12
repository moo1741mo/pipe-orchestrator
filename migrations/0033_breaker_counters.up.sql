-- The circuit breaker's counters live on the row the state belongs to.
--
-- quota_state has carried `circuit` and `circuit_opened_at` since 0001 and nothing read or wrote
-- them, which made an unimplemented breaker look implemented. The count and the last failure time
-- are what the threshold and the window are measured against, so they sit beside the state.
ALTER TABLE quota_state ADD COLUMN consecutive_failures int NOT NULL DEFAULT 0
    CHECK (consecutive_failures >= 0);
ALTER TABLE quota_state ADD COLUMN last_failure_at timestamptz;
ALTER TABLE quota_state ADD CONSTRAINT quota_state_open_names_its_time
    CHECK (circuit <> 'open' OR circuit_opened_at IS NOT NULL);

-- M2 step 6: the five failure answers need somewhere to put their answer.
--
-- A stage that is waiting says why and until when; an attempt that is being retried counts how
-- many times it has been, so the bound is a fact on the row rather than a number in a caller.
ALTER TABLE stage ADD COLUMN next_attempt_at timestamptz;
ALTER TABLE stage ADD COLUMN waiting_reason text;

ALTER TABLE attempt ADD COLUMN retry_count int NOT NULL DEFAULT 0;
ALTER TABLE attempt ADD CONSTRAINT attempt_retry_count_non_negative CHECK (retry_count >= 0);

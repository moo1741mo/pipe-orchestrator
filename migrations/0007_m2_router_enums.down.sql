-- Reversal of 0007. Removing enum values is not possible in place, so each type is
-- rebuilt from its original value list; a row still using a new value makes the cast
-- fail, which is the intended refusal rather than a silent data loss.

ALTER TABLE attempt ALTER COLUMN status TYPE text;
DROP TYPE attempt_status;
CREATE TYPE attempt_status AS ENUM ('ok', 'invalid_output', 'provider_error', 'parked');
ALTER TABLE attempt ALTER COLUMN status TYPE attempt_status USING status::attempt_status;

ALTER TABLE stage ALTER COLUMN state DROP DEFAULT;
ALTER TABLE stage ALTER COLUMN state TYPE text;
DROP TYPE stage_state;
CREATE TYPE stage_state AS ENUM (
    'pending', 'ready', 'authoring', 'gating', 'repairing', 'in_review', 'passed',
    'awaiting_approval', 'approved', 'failed', 'escalated', 'human_takeover',
    'rerun_on_higher_tier', 'waiting_capacity', 'invalidated');
ALTER TABLE stage ALTER COLUMN state TYPE stage_state USING state::stage_state;
ALTER TABLE stage ALTER COLUMN state SET DEFAULT 'pending';

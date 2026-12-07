-- M2 step 1: the stage and attempt states the router needs.
-- Activation itself is not a database state: the allowlist is the committed file
-- fixtures/provider_activation.json, and the gate that validates it is
-- src/pipe/activation.py. provider.status stays descriptive and is never read for
-- routing.
--
-- The values are added in their own file, because PostgreSQL refuses to let a
-- transaction use an enum value it added in the same transaction; 0008 uses them.

ALTER TYPE stage_state ADD VALUE IF NOT EXISTS 'waiting_provider';
ALTER TYPE stage_state ADD VALUE IF NOT EXISTS 'waiting_reconciliation';
ALTER TYPE attempt_status ADD VALUE IF NOT EXISTS 'provider_unavailable';
ALTER TYPE attempt_status ADD VALUE IF NOT EXISTS 'ambiguous';
ALTER TYPE attempt_status ADD VALUE IF NOT EXISTS 'context_overflow';


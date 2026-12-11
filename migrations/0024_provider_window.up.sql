-- R9-7: a per-minute token window is a rate, not a request size.
--
-- The provider refuses a call when the minute's token budget is spent: "Request too large for model
-- `openai/gpt-oss-120b` ... service tier `on_demand` on tokens per minute (TPM): Limit 8000,
-- Requested 10888". The limit is the window's budget and the requested number is the size of the
-- request, and comparing them is what decides the remedy: a request at or under the budget was
-- refused because the window was partly spent, so the fix is the wait the provider named; a request
-- over the whole budget can never be made to fit by waiting, so the ask comes down to it as well.
--
-- The window is keyed by the model and the service tier, because those are the two things that pick
-- the budget: on_demand and flex are separate windows for the same model, and a refusal on one says
-- nothing about the other.
CREATE TABLE provider_window (
    id uuid PRIMARY KEY,
    provider_id text NOT NULL,
    model_id text NOT NULL,
    service_tier text NOT NULL,
    window_kind text NOT NULL,
    limit_units int NOT NULL,
    requested_units int,
    retry_after_seconds numeric,
    observed_attempt_id uuid REFERENCES attempt(id) ON DELETE SET NULL,
    measured_at timestamptz NOT NULL,
    UNIQUE (provider_id, model_id, service_tier, window_kind)
);

-- What the refusal was measured against, and what came of the wait it earned. The tier is the
-- provider's service tier, which is not the model tier in attempt.tier: one is the provider's
-- billing class for the call, the other is this project's own T0-T3 ladder.
ALTER TABLE attempt ADD COLUMN provider_service_tier text;
ALTER TABLE attempt ADD COLUMN waited_seconds numeric;
ALTER TABLE attempt ADD COLUMN wait_outcome text;

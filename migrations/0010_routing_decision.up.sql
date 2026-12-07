-- M2 step 3: the record of how a call was routed, kept per attempt.
--
-- A refusal is recorded as well as an allowance: the row says which pin, model and provider
-- were resolved, what the stage required, what the model declared, and why it was allowed or
-- refused. Nothing here is rewritten: a second decision for the same attempt is refused.

CREATE TABLE routing_decision (
    id uuid PRIMARY KEY,
    attempt_id uuid REFERENCES attempt(id) ON DELETE CASCADE,
    stage_key text NOT NULL,
    role text NOT NULL,
    pin_model_id text NOT NULL,
    provider_id text NOT NULL,
    model_id text NOT NULL,
    pinned_on date NOT NULL,
    capabilities_required text[] NOT NULL,
    capabilities_model text[] NOT NULL,
    capability_ok boolean NOT NULL,
    data_class data_class NOT NULL,
    allowed_data_classes data_class[] NOT NULL,
    data_class_ok boolean NOT NULL,
    activated_provider text,
    decision text NOT NULL CHECK (decision IN ('allowed', 'refused')),
    reason text NOT NULL,
    decided_at timestamptz NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX routing_decision_one_per_attempt
    ON routing_decision (attempt_id) WHERE attempt_id IS NOT NULL;

CREATE OR REPLACE FUNCTION routing_decision_immutable() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'a routing decision is a record: it is not edited or deleted';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER routing_decision_immutable_trigger
    BEFORE UPDATE OR DELETE ON routing_decision
    FOR EACH ROW EXECUTE FUNCTION routing_decision_immutable();

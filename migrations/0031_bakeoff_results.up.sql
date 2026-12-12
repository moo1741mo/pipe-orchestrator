-- The bake-off's measurements, one row per model per task per day it was measured.
--
-- The table is the record the gate cites, so it holds what was measured and not what was concluded:
-- the pass or fail for one task, the tokens the provider reported for it, and the attempt that
-- produced it. The pass rate and the tier label are derived from these rows against the recorded
-- floors, which is why neither is a column here: a stored label would be a second place the answer
-- could drift, and the tier decision is meant to be recomputable from the measurements plus the
-- recorded thresholds.
CREATE TABLE bakeoff_result (
    id uuid PRIMARY KEY,
    provider_id text NOT NULL REFERENCES provider(id),
    model_id text NOT NULL REFERENCES model_registry(id),
    task text NOT NULL,
    passed boolean NOT NULL,
    tokens_in integer NOT NULL CHECK (tokens_in >= 0),
    tokens_out integer NOT NULL CHECK (tokens_out >= 0),
    attempt_id uuid REFERENCES attempt(id),
    measured_on date NOT NULL,
    UNIQUE (model_id, task, measured_on)
);

CREATE INDEX bakeoff_result_model_idx ON bakeoff_result (model_id, measured_on);

-- A model may only be measured on a provider it belongs to: the same rule the attempt table
-- carries, so a table row cannot describe a pairing the registry does not have.
CREATE OR REPLACE FUNCTION bakeoff_result_model_belongs() RETURNS trigger AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM model_registry
                    WHERE id = NEW.model_id AND provider_id = NEW.provider_id) THEN
        RAISE EXCEPTION 'bake-off row names model % on provider %, and that model does not belong '
                        'to that provider', NEW.model_id, NEW.provider_id;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER bakeoff_result_model_belongs_trg
    BEFORE INSERT OR UPDATE ON bakeoff_result
    FOR EACH ROW EXECUTE FUNCTION bakeoff_result_model_belongs();

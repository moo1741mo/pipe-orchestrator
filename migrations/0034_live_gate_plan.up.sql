-- An attempt may acquire one live gate plan. It cannot resume with different inputs or versions.
CREATE TABLE attempt_gate_plan (
    attempt_id uuid PRIMARY KEY REFERENCES attempt(id) ON DELETE CASCADE,
    source_tree_hash text NOT NULL,
    plan_hash text NOT NULL,
    plan_json jsonb NOT NULL
);

ALTER TABLE gate_result ADD COLUMN manifest_sha256 text
    CHECK (manifest_sha256 IS NULL OR manifest_sha256 ~ '^[a-f0-9]{64}$');

ALTER TABLE gate_result ADD COLUMN resolved_entrypoint text;
ALTER TABLE gate_result ADD COLUMN runtime_argv jsonb;

-- Pin rows and new run provenance are evidence, not mutable plan inputs. Allow the result's
-- single attachment to be performed by the existing writer without changing any other column.
CREATE FUNCTION forbid_live_gate_plan_change() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'attempt live gate plan is immutable';
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER live_gate_plan_immutable BEFORE UPDATE ON attempt_gate_plan
FOR EACH ROW EXECUTE FUNCTION forbid_live_gate_plan_change();

CREATE FUNCTION forbid_live_gate_provenance_change() RETURNS trigger AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM attempt_gate_plan WHERE attempt_id = OLD.attempt_id) THEN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'committed live gate evidence is immutable';
        END IF;
        IF (to_jsonb(NEW) - 'bundle_id') IS DISTINCT FROM (to_jsonb(OLD) - 'bundle_id') THEN
            RAISE EXCEPTION 'committed live gate evidence is immutable';
        END IF;
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER live_gate_provenance_immutable BEFORE UPDATE OR DELETE ON gate_result
FOR EACH ROW EXECUTE FUNCTION forbid_live_gate_provenance_change();

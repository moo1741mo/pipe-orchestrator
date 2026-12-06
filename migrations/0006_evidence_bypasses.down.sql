-- Revert 0006 to the 0005 rules. The foreign key goes back to ON DELETE SET NULL; that
-- is the state 0005 left, and a database that has rows in it still accepts the change.

DROP TRIGGER IF EXISTS bundle_immutable ON bundle;
DROP FUNCTION IF EXISTS forbid_bundle_change();

ALTER TABLE gate_result DROP CONSTRAINT IF EXISTS gate_result_bundle_id_fkey;
ALTER TABLE gate_result ADD CONSTRAINT gate_result_bundle_id_fkey
    FOREIGN KEY (bundle_id) REFERENCES bundle(id) ON DELETE SET NULL;

CREATE OR REPLACE FUNCTION forbid_gate_result_change() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        IF OLD.bundle_id IS NOT NULL THEN
            RAISE EXCEPTION 'gate_result % belongs to bundle %: evidence is immutable',
                OLD.id, OLD.bundle_id;
        END IF;
        RETURN OLD;
    END IF;
    IF OLD.bundle_id IS NOT NULL AND (
           NEW.status <> OLD.status
        OR NEW.raw_output_ref <> OLD.raw_output_ref
        OR NEW.score IS DISTINCT FROM OLD.score
        OR NEW.duration_ms <> OLD.duration_ms
        OR NEW.exit_code <> OLD.exit_code
        OR NEW.started_at <> OLD.started_at
        OR NEW.tool_version <> OLD.tool_version
        OR NEW.source_tree_hash <> OLD.source_tree_hash
        OR NEW.attempt_id <> OLD.attempt_id
        OR NEW.gate_def_id <> OLD.gate_def_id
        OR NEW.gate_def_version <> OLD.gate_def_version
        OR NEW.bundle_id <> OLD.bundle_id) THEN
        RAISE EXCEPTION 'gate_result % is attached to bundle %: evidence is immutable once attached',
            OLD.id, OLD.bundle_id;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION forbid_finding_change() RETURNS trigger AS $$
DECLARE
    attached uuid;
BEGIN
    SELECT bundle_id INTO attached FROM gate_result WHERE id = OLD.gate_result_id;
    IF attached IS NOT NULL THEN
        RAISE EXCEPTION 'finding % belongs to a result attached to bundle %: evidence is immutable',
            OLD.id, attached;
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS finding_immutable ON finding;
CREATE TRIGGER finding_immutable BEFORE UPDATE OR DELETE ON finding
FOR EACH ROW EXECUTE FUNCTION forbid_finding_change();

CREATE OR REPLACE FUNCTION keep_defect_identity() RETURNS trigger AS $$
BEGIN
    IF NEW.review_id <> OLD.review_id
       OR NEW.local_id <> OLD.local_id
       OR NEW.severity <> OLD.severity
       OR NEW.description <> OLD.description
       OR NEW.required_fix <> OLD.required_fix THEN
        RAISE EXCEPTION 'defect % is a finding of record: only its state and change log may move',
            OLD.id;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

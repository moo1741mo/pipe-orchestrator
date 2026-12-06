-- 0006: the immutability rules in 0005 can be bypassed (M1 delta review D-41).
--
-- 1. A comparison with NULL is never true, so `NEW.bundle_id <> OLD.bundle_id` was NULL
--    when a row was detached, and `UPDATE gate_result SET bundle_id = NULL` went through.
--    The row was then unattached, editable and deletable. Every compared column now uses
--    IS DISTINCT FROM, so a NULL on either side is a change.
-- 2. Deleting the bundle did the same through the foreign key's ON DELETE SET NULL. The
--    key now refuses the delete while a result points at it (ON DELETE RESTRICT).
-- 3. A finding could be inserted into a result that was already attached, so evidence
--    could grow after a reviewer had read it. INSERT is covered by the same rule now.
-- 4. A defect's location is part of its identity: a finding cannot be moved to another
--    line after the reviewer read it.
-- 5. A bundle is immutable once a result points at it: its hash and version list are
--    exactly what the reviewer was shown.

ALTER TABLE gate_result DROP CONSTRAINT IF EXISTS gate_result_bundle_id_fkey;
ALTER TABLE gate_result ADD CONSTRAINT gate_result_bundle_id_fkey
    FOREIGN KEY (bundle_id) REFERENCES bundle(id) ON DELETE RESTRICT;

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
           NEW.status IS DISTINCT FROM OLD.status
        OR NEW.raw_output_ref IS DISTINCT FROM OLD.raw_output_ref
        OR NEW.score IS DISTINCT FROM OLD.score
        OR NEW.duration_ms IS DISTINCT FROM OLD.duration_ms
        OR NEW.exit_code IS DISTINCT FROM OLD.exit_code
        OR NEW.started_at IS DISTINCT FROM OLD.started_at
        OR NEW.tool_version IS DISTINCT FROM OLD.tool_version
        OR NEW.source_tree_hash IS DISTINCT FROM OLD.source_tree_hash
        OR NEW.attempt_id IS DISTINCT FROM OLD.attempt_id
        OR NEW.gate_def_id IS DISTINCT FROM OLD.gate_def_id
        OR NEW.gate_def_version IS DISTINCT FROM OLD.gate_def_version
        OR NEW.bundle_id IS DISTINCT FROM OLD.bundle_id) THEN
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
    IF TG_OP = 'INSERT' THEN
        SELECT bundle_id INTO attached FROM gate_result WHERE id = NEW.gate_result_id;
        IF attached IS NOT NULL THEN
            RAISE EXCEPTION 'a finding for gate_result % cannot be added: it belongs to bundle %',
                NEW.gate_result_id, attached;
        END IF;
        RETURN NEW;
    END IF;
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
CREATE TRIGGER finding_immutable BEFORE INSERT OR UPDATE OR DELETE ON finding
FOR EACH ROW EXECUTE FUNCTION forbid_finding_change();

CREATE OR REPLACE FUNCTION keep_defect_identity() RETURNS trigger AS $$
BEGIN
    IF NEW.review_id IS DISTINCT FROM OLD.review_id
       OR NEW.local_id IS DISTINCT FROM OLD.local_id
       OR NEW.severity IS DISTINCT FROM OLD.severity
       OR NEW.location IS DISTINCT FROM OLD.location
       OR NEW.description IS DISTINCT FROM OLD.description
       OR NEW.required_fix IS DISTINCT FROM OLD.required_fix THEN
        RAISE EXCEPTION 'defect % is a finding of record: only its state and change log may move',
            OLD.id;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION forbid_bundle_change() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        IF EXISTS (SELECT 1 FROM gate_result WHERE bundle_id = OLD.id) THEN
            RAISE EXCEPTION 'bundle % has evidence attached: it cannot be deleted', OLD.id;
        END IF;
        RETURN OLD;
    END IF;
    IF EXISTS (SELECT 1 FROM gate_result WHERE bundle_id = OLD.id)
       AND (NEW.bundle_hash IS DISTINCT FROM OLD.bundle_hash
            OR NEW.version_ids IS DISTINCT FROM OLD.version_ids) THEN
        RAISE EXCEPTION 'bundle % has evidence attached: its hash and versions cannot change',
            OLD.id;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS bundle_immutable ON bundle;
CREATE TRIGGER bundle_immutable BEFORE UPDATE OR DELETE ON bundle
FOR EACH ROW EXECUTE FUNCTION forbid_bundle_change();

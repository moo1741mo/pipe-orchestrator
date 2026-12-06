-- 0005: evidence is immutable once it is attached to a bundle (M1 review D-37).
--
-- 1. A gate result is attached to a bundle once. After that, every column that carries
--    evidence refuses a change: re-recording cannot rewrite what a reviewer was shown.
-- 2. A finding belongs to a result; it cannot be deleted or rewritten while its result
--    is attached.
-- 3. A review is history. It is inserted once per (stage, round) and never updated.
-- 4. A defect keeps its identity columns; only its state and change log move, because the
--    repair round writes the change log against the defect it answers.

ALTER TABLE review ADD CONSTRAINT review_stage_round_unique UNIQUE (stage_id, outer_round);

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

CREATE TRIGGER gate_result_immutable BEFORE UPDATE OR DELETE ON gate_result
FOR EACH ROW EXECUTE FUNCTION forbid_gate_result_change();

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

CREATE TRIGGER finding_immutable BEFORE UPDATE OR DELETE ON finding
FOR EACH ROW EXECUTE FUNCTION forbid_finding_change();

CREATE OR REPLACE FUNCTION forbid_review_change() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'review % is history: record a new review for a new round instead of rewriting it',
        OLD.id;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER review_immutable BEFORE UPDATE OR DELETE ON review
FOR EACH ROW EXECUTE FUNCTION forbid_review_change();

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

CREATE TRIGGER defect_identity BEFORE UPDATE ON defect
FOR EACH ROW EXECUTE FUNCTION keep_defect_identity();

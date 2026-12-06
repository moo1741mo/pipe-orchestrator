-- 0004: round-4 review fixes (D-20, D-21, D-23 and the gate gaps of the round-3 verdict).
--
-- 1. D-23: the data-class trigger now also fires on stage_id, and an attempt's
--    stage_id is immutable outright. Moving an attempt to a stage in another project
--    used to walk straight past the boundary check.
-- 2. D-21: gate_def rows are immutable. A definition change is a new version; the
--    same (id, version) can never be rewritten, so blocking cannot be flipped without
--    a bump and a reason.
-- 3. D-20: a gate result carries the run that produced it: exit code, start time,
--    tool version and the hash of the source tree it ran against. A result without
--    them cannot be stored, and a bundle refuses a result whose tree hash differs
--    from the bundle's own.
-- 4. D-22: a review of an external paste has no stored bundle, so bundle_id becomes
--    nullable and the review carries the evidence reference instead.
-- 5. Gate gap GG-07: row triggers do not see TRUNCATE, so the history tables get
--    statement triggers as well.

ALTER TABLE gate_result ADD COLUMN exit_code int;
ALTER TABLE gate_result ADD COLUMN started_at timestamptz;
ALTER TABLE gate_result ADD COLUMN tool_version text NOT NULL DEFAULT '';
ALTER TABLE gate_result ADD COLUMN source_tree_hash text NOT NULL DEFAULT '';

-- Every result written from now on must carry its run. The defaults above exist only
-- so the columns can be added; drop them so an insert without evidence fails.
ALTER TABLE gate_result ALTER COLUMN exit_code SET NOT NULL;
ALTER TABLE gate_result ALTER COLUMN started_at SET NOT NULL;

ALTER TABLE review ALTER COLUMN bundle_id DROP NOT NULL;
ALTER TABLE review ADD COLUMN evidence_ref text NOT NULL DEFAULT '';

CREATE OR REPLACE FUNCTION check_attempt_data_class() RETURNS trigger AS $$
DECLARE
    v_class data_class;
    v_allowed data_class[];
    v_model_provider text;
    v_model_enabled boolean;
BEGIN
    IF TG_OP = 'UPDATE' AND NEW.stage_id <> OLD.stage_id THEN
        RAISE EXCEPTION 'attempt %: stage_id is immutable (% -> %); moving an attempt between '
            'projects would move it across a data boundary', NEW.id, OLD.stage_id, NEW.stage_id;
    END IF;

    SELECT m.provider_id, m.enabled INTO v_model_provider, v_model_enabled
      FROM model_registry m
     WHERE m.provider_id = NEW.provider_id AND m.model_id = NEW.model_id;

    IF v_model_provider IS NULL THEN
        RAISE EXCEPTION 'attempt %: model % does not belong to provider % (no registry row)',
            NEW.id, NEW.model_id, NEW.provider_id;
    END IF;
    IF NOT v_model_enabled THEN
        RAISE EXCEPTION 'attempt %: model % is disabled', NEW.id, NEW.model_id;
    END IF;

    SELECT p.data_class, pr.allowed_data_classes
      INTO v_class, v_allowed
      FROM stage s
      JOIN project p ON p.id = s.project_id
      JOIN provider pr ON pr.id = v_model_provider
     WHERE s.id = NEW.stage_id;
    IF v_class IS NULL THEN
        RAISE EXCEPTION 'attempt % references an unknown stage/provider', NEW.id;
    END IF;
    IF NOT (v_class = ANY (v_allowed)) THEN
        RAISE EXCEPTION 'data boundary violation: provider % is not allowed for data class %',
            v_model_provider, v_class;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS attempt_data_class ON attempt;
CREATE TRIGGER attempt_data_class BEFORE INSERT OR UPDATE OF provider_id, model_id, stage_id ON attempt
FOR EACH ROW EXECUTE FUNCTION check_attempt_data_class();

CREATE OR REPLACE FUNCTION forbid_gate_def_change() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'gate_def (%, version %) is immutable: a change is a new version with a reason',
        OLD.id, OLD.version;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER gate_def_immutable BEFORE UPDATE OR DELETE ON gate_def
FOR EACH ROW EXECUTE FUNCTION forbid_gate_def_change();

CREATE TRIGGER review_no_truncate BEFORE TRUNCATE ON review
FOR EACH STATEMENT EXECUTE FUNCTION forbid_truncate();

CREATE TRIGGER defect_no_truncate BEFORE TRUNCATE ON defect
FOR EACH STATEMENT EXECUTE FUNCTION forbid_truncate();

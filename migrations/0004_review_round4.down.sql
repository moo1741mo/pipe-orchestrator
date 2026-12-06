-- Reverting 0004 (D-28: this file must not fail on this project's own review rows).
--
-- Under 0004 a review of an external paste may have no bundle. The pre-0004 schema
-- requires one, and inventing a bundle for a review that never had one would rewrite
-- history, so this file refuses with a message that names the rows and says what to do,
-- instead of failing halfway through with a bare not-null violation.
DO $$
DECLARE
    orphan int;
BEGIN
    SELECT count(*) INTO orphan FROM review WHERE bundle_id IS NULL;
    IF orphan > 0 THEN
        RAISE EXCEPTION 'down refused: % review row(s) have no bundle_id (recorded against an '
            'external paste under 0004). Give each one a bundle or delete it, then revert again.',
            orphan;
    END IF;
END;
$$;

DROP TRIGGER IF EXISTS defect_no_truncate ON defect;
DROP TRIGGER IF EXISTS review_no_truncate ON review;
DROP TRIGGER IF EXISTS gate_def_immutable ON gate_def;
DROP FUNCTION IF EXISTS forbid_gate_def_change();

ALTER TABLE review DROP CONSTRAINT IF EXISTS review_evidence_ref_present;
ALTER TABLE review DROP COLUMN IF EXISTS evidence_ref;
ALTER TABLE review ALTER COLUMN bundle_id SET NOT NULL;

DROP TRIGGER IF EXISTS attempt_data_class ON attempt;

CREATE OR REPLACE FUNCTION check_attempt_data_class() RETURNS trigger AS $$
DECLARE
    v_class data_class;
    v_allowed data_class[];
    v_model_provider text;
    v_model_enabled boolean;
BEGIN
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

CREATE TRIGGER attempt_data_class BEFORE INSERT OR UPDATE OF provider_id, model_id ON attempt
FOR EACH ROW EXECUTE FUNCTION check_attempt_data_class();

ALTER TABLE gate_result DROP CONSTRAINT IF EXISTS gate_result_tree_hash_present;
ALTER TABLE gate_result DROP CONSTRAINT IF EXISTS gate_result_tool_version_present;
ALTER TABLE gate_result DROP COLUMN IF EXISTS source_tree_hash;
ALTER TABLE gate_result DROP COLUMN IF EXISTS tool_version;
ALTER TABLE gate_result DROP COLUMN IF EXISTS started_at;
ALTER TABLE gate_result DROP COLUMN IF EXISTS exit_code;

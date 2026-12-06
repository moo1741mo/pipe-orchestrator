-- 0004: round-4 review fixes (D-20, D-21, D-23, D-29 and the gate gaps of the round-3 verdict).
--
-- Amended for D-28 in the hand-fixed delta: the new columns are added nullable, the rows
-- that already exist are backfilled from what they do carry, and only then is each column
-- made NOT NULL. The empty-string defaults are gone: a row without its run fails instead of
-- storing ''. The down file refuses, with a message, instead of failing on this project's
-- own review rows.
--
-- 1. D-23: the data-class trigger also fires on stage_id, and an attempt's stage_id is
--    immutable outright. Moving an attempt to a stage in another project used to walk
--    straight past the boundary check.
-- 2. D-21: gate_def rows are immutable. A definition change is a new version.
-- 3. D-20: a gate result carries the run that produced it: exit code, start time, tool
--    version and the hash of the source tree it ran against.
-- 4. D-22: a review of an external paste has no stored bundle, so bundle_id becomes
--    nullable and the review carries the evidence reference instead.
-- 5. D-29: the data-class trigger refuses an attempt from a provider whose status is not
--    'active', so the breach runbook's "set the provider to disabled" step stops work.
-- 6. Gate gap GG-07: statement triggers, because row triggers do not see TRUNCATE.

ALTER TABLE gate_result ADD COLUMN exit_code int;
ALTER TABLE gate_result ADD COLUMN started_at timestamptz;
ALTER TABLE gate_result ADD COLUMN tool_version text;
ALTER TABLE gate_result ADD COLUMN source_tree_hash text;

-- Backfill from what the existing rows carry, so this applies to a populated database
-- (D-28). The placeholder text says what it is: a row written before this column existed
-- cannot be given evidence it never had.
UPDATE gate_result
   SET exit_code = CASE status
                       WHEN 'pass' THEN 0
                       WHEN 'fail' THEN 1
                       ELSE 2
                   END,
       started_at = run_at,
       tool_version = 'backfilled-by-0004 (row predates tool versioning)',
       source_tree_hash = 'backfilled-by-0004 (row predates source-tree hashes)'
 WHERE exit_code IS NULL
    OR started_at IS NULL
    OR tool_version IS NULL
    OR source_tree_hash IS NULL;

ALTER TABLE gate_result ALTER COLUMN exit_code SET NOT NULL;
ALTER TABLE gate_result ALTER COLUMN started_at SET NOT NULL;
ALTER TABLE gate_result ALTER COLUMN tool_version SET NOT NULL;
ALTER TABLE gate_result ALTER COLUMN source_tree_hash SET NOT NULL;

-- A result with an empty tool version or an empty tree hash is a result without evidence.
ALTER TABLE gate_result ADD CONSTRAINT gate_result_tool_version_present CHECK (tool_version <> '');
ALTER TABLE gate_result ADD CONSTRAINT gate_result_tree_hash_present CHECK (source_tree_hash <> '');

ALTER TABLE review ADD COLUMN evidence_ref text;
UPDATE review SET evidence_ref = 'bundle:' || bundle_id::text WHERE evidence_ref IS NULL;
ALTER TABLE review ALTER COLUMN evidence_ref SET NOT NULL;
ALTER TABLE review ADD CONSTRAINT review_evidence_ref_present CHECK (evidence_ref <> '');
ALTER TABLE review ALTER COLUMN bundle_id DROP NOT NULL;

CREATE OR REPLACE FUNCTION check_attempt_data_class() RETURNS trigger AS $$
DECLARE
    v_class data_class;
    v_allowed data_class[];
    v_model_provider text;
    v_model_enabled boolean;
    v_provider_status text;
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

    SELECT p.data_class, pr.allowed_data_classes, pr.status
      INTO v_class, v_allowed, v_provider_status
      FROM stage s
      JOIN project p ON p.id = s.project_id
      JOIN provider pr ON pr.id = v_model_provider
     WHERE s.id = NEW.stage_id;
    IF v_class IS NULL THEN
        RAISE EXCEPTION 'attempt % references an unknown stage/provider', NEW.id;
    END IF;
    -- D-29: a provider that is not active cannot take work.
    IF v_provider_status <> 'active' THEN
        RAISE EXCEPTION 'provider % is %: only an active provider may take an attempt',
            v_model_provider, v_provider_status;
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

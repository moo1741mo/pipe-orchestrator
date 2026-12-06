-- 0002: close two gaps in the invariant layer found in the M1 review (D-03, D-04).
--
-- 1. The data-class trigger fired only on INSERT. An UPDATE of provider_id or
--    model_id walked straight past the boundary, and nothing checked that the
--    model actually belongs to the provider named on the attempt.
-- 2. The bundle row gains render_hash, so the artifact-set hash (bundle_hash,
--    which the plan fixes) stays distinct from the hash of the rendered text.

CREATE OR REPLACE FUNCTION check_attempt_data_class() RETURNS trigger AS $$
DECLARE
    v_class data_class;
    v_allowed data_class[];
    v_model_provider text;
    v_model_enabled boolean;
BEGIN
    -- The provider is derived from the model registry, never trusted from the row.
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
CREATE TRIGGER attempt_data_class BEFORE INSERT OR UPDATE OF provider_id, model_id ON attempt
FOR EACH ROW EXECUTE FUNCTION check_attempt_data_class();

ALTER TABLE bundle ADD COLUMN render_hash text;

-- Row triggers do not see TRUNCATE. The append-only tables get statement triggers.
CREATE OR REPLACE FUNCTION forbid_truncate() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'append-only table %: TRUNCATE is not allowed', TG_TABLE_NAME;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER event_log_no_truncate BEFORE TRUNCATE ON event_log
FOR EACH STATEMENT EXECUTE FUNCTION forbid_truncate();

CREATE TRIGGER artifact_version_no_truncate BEFORE TRUNCATE ON artifact_version
FOR EACH STATEMENT EXECUTE FUNCTION forbid_truncate();

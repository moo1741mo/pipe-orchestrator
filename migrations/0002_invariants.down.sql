DROP TRIGGER IF EXISTS attempt_data_class ON attempt;
CREATE TRIGGER attempt_data_class BEFORE INSERT ON attempt
FOR EACH ROW EXECUTE FUNCTION check_attempt_data_class();

CREATE OR REPLACE FUNCTION check_attempt_data_class() RETURNS trigger AS $$
DECLARE
    v_class data_class;
    v_allowed data_class[];
BEGIN
    SELECT p.data_class, pr.allowed_data_classes
      INTO v_class, v_allowed
      FROM stage s
      JOIN project p ON p.id = s.project_id
      JOIN provider pr ON pr.id = NEW.provider_id
     WHERE s.id = NEW.stage_id;
    IF v_class IS NULL THEN
        RAISE EXCEPTION 'attempt % references an unknown stage/provider', NEW.id;
    END IF;
    IF NOT (v_class = ANY (v_allowed)) THEN
        RAISE EXCEPTION 'data boundary violation: provider % is not allowed for data class %',
            NEW.provider_id, v_class;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

ALTER TABLE bundle DROP COLUMN IF EXISTS render_hash;

DROP TRIGGER IF EXISTS event_log_no_truncate ON event_log;
DROP TRIGGER IF EXISTS artifact_version_no_truncate ON artifact_version;
DROP FUNCTION IF EXISTS forbid_truncate();

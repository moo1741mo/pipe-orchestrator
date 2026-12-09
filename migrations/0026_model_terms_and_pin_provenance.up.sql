-- R9-13: a model row carries its own terms, and a pin carries the record that made it.
--
-- The provider's services agreement is not the model's terms: an open-weight model can carry its own
-- licence, and the console lists terms per model id. So the model row records the clause as it was
-- read, the page it was read from and the date it was read, and src/pipe/pins.py refuses to pin a
-- model whose terms are missing, unreadable or older than the staleness bound in
-- src/pipe/failures.py. A terms reference older than that bound is unverified rather than current,
-- and it is the same bound the minute window uses because it answers the same question: is this
-- number still a description of the thing, or a description of what it used to be.
--
-- A pin is the record of a model choice, so it names the decision record that authorised it and the
-- basis in words. That is what separates a model change from a provider change: the pin moves, the
-- provider does not, and the record says which. The trigger refuses a pin that changes its model
-- without restating that provenance, because a pin that quietly keeps the old basis describes a
-- decision nobody made.
ALTER TABLE model_registry ADD COLUMN terms_reference text;
ALTER TABLE model_registry ADD COLUMN terms_source text;
ALTER TABLE model_registry ADD COLUMN terms_checked_on date;

ALTER TABLE stage_model_pin ADD COLUMN record_path text;
ALTER TABLE stage_model_pin ADD COLUMN basis text;

-- Existing rows predate the columns, so the constraint is added NOT VALID: they are exempt, every
-- row inserted or updated from here on must carry both.
ALTER TABLE stage_model_pin ADD CONSTRAINT stage_model_pin_provenance
    CHECK (record_path IS NOT NULL AND basis IS NOT NULL) NOT VALID;

CREATE OR REPLACE FUNCTION check_pin_reprovenance() RETURNS trigger AS $$
BEGIN
    IF NEW.primary_model_id IS DISTINCT FROM OLD.primary_model_id
       OR NEW.fallback_model_ids IS DISTINCT FROM OLD.fallback_model_ids THEN
        IF NEW.record_path IS NOT DISTINCT FROM OLD.record_path
           AND NEW.basis IS NOT DISTINCT FROM OLD.basis THEN
            RAISE EXCEPTION 'a pin that changes its model must restate its provenance: % on % keeps '
                'record_path % and basis %, so the row would name a record that made a different '
                'choice. Set record_path and basis to the record that made the new one.',
                NEW.stage_key, NEW.role, OLD.record_path, OLD.basis;
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER stage_model_pin_reprovenance BEFORE UPDATE ON stage_model_pin
FOR EACH ROW EXECUTE FUNCTION check_pin_reprovenance();

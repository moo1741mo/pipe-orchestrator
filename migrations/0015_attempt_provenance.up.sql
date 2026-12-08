-- M2 step 9: the attempt row is the authoritative record of the pin it was made under and of
-- what actually served it.
--
-- The deviation flag is tied to the ids by a CHECK, so a row where the flag disagrees with the
-- ids cannot exist at all: "different models with the flag false" and "identical models with the
-- flag true" are unrepresentable rather than merely rejected by a caller. A completed attempt
-- must name the model and provider that served it, and the pin captured at construction is not
-- rewritten by a later configuration change.

ALTER TABLE attempt RENAME COLUMN deviation TO is_deviation;

ALTER TABLE attempt
    ADD COLUMN pinned_model_id text,
    ADD COLUMN pinned_provider_id text,
    ADD COLUMN serving_model_id text,
    ADD COLUMN serving_provider_id text,
    ADD COLUMN deviation_reason text,
    ADD COLUMN pin_revision text,
    -- Which kind of thing served the call. A stub is not a provider: recording it as one would
    -- make a test run look like a live call, so the row says which it was.
    ADD COLUMN serving_transport text;

-- Rows written before this step recorded the pinned values in model_id/provider_id.
UPDATE attempt
   SET pinned_model_id = model_id,
       pinned_provider_id = provider_id
 WHERE pinned_model_id IS NULL;

ALTER TABLE attempt
    ADD CONSTRAINT attempt_pinned_pair_together
    CHECK ((pinned_model_id IS NULL) = (pinned_provider_id IS NULL)) NOT VALID;

ALTER TABLE attempt
    ADD CONSTRAINT attempt_serving_pair_together
    CHECK ((serving_model_id IS NULL) = (serving_provider_id IS NULL)) NOT VALID;

-- The flag and the ids cannot disagree. With no serving model there is no deviation; with one,
-- the flag is exactly "the model that served is not the model that was pinned".
ALTER TABLE attempt
    ADD CONSTRAINT attempt_deviation_matches_ids CHECK (
        CASE WHEN serving_model_id IS NULL THEN is_deviation = false
             ELSE is_deviation = (serving_model_id IS DISTINCT FROM pinned_model_id) END
    );

ALTER TABLE attempt
    ADD CONSTRAINT attempt_serving_transport_known
    CHECK (serving_transport IS NULL OR serving_transport IN ('live', 'stub')) NOT VALID;

-- A completed attempt must say what served it. The rule binds every attempt that carries a pin,
-- which is every attempt built at the attempt boundary; a row with no pin is a fixture written
-- before this step, and it cannot claim a provider served it because it names none.
ALTER TABLE attempt
    ADD CONSTRAINT attempt_completed_has_serving_model
    CHECK (status <> 'ok' OR pinned_model_id IS NULL
           OR (serving_model_id IS NOT NULL AND serving_provider_id IS NOT NULL
               AND serving_transport IS NOT NULL))
    NOT VALID;

CREATE OR REPLACE FUNCTION attempt_provenance_immutable() RETURNS trigger AS $$
BEGIN
    IF OLD.pinned_model_id IS DISTINCT FROM NEW.pinned_model_id
       OR OLD.pinned_provider_id IS DISTINCT FROM NEW.pinned_provider_id
       OR OLD.pin_revision IS DISTINCT FROM NEW.pin_revision THEN
        RAISE EXCEPTION 'an attempt records the pin it was made under: pinned facts are not edited';
    END IF;
    IF OLD.serving_model_id IS NOT NULL
       AND (OLD.serving_model_id IS DISTINCT FROM NEW.serving_model_id
            OR OLD.serving_provider_id IS DISTINCT FROM NEW.serving_provider_id) THEN
        RAISE EXCEPTION 'an attempt records what served it once: serving facts are not rewritten';
    END IF;
    IF OLD.serving_transport IS NOT NULL
       AND OLD.serving_transport IS DISTINCT FROM NEW.serving_transport THEN
        RAISE EXCEPTION 'an attempt records how it was served once: a stub is not relabelled a live call';
    END IF;
    IF OLD.deviation_reason IS NOT NULL
       AND OLD.deviation_reason IS DISTINCT FROM NEW.deviation_reason THEN
        RAISE EXCEPTION 'an attempt records why it deviated once: the reason is not rewritten';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER attempt_provenance_immutable_trigger
    BEFORE UPDATE ON attempt
    FOR EACH ROW EXECUTE FUNCTION attempt_provenance_immutable();

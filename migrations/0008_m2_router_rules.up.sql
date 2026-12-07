-- M2 step 1: the columns, constraints and terms history that go with the enum
-- values added in 0007.

ALTER TABLE attempt
    ADD COLUMN provider_request_id text,
    ADD COLUMN tokens_estimated_in int,
    ADD COLUMN tokens_estimated_out int,
    ADD COLUMN usage_available boolean NOT NULL DEFAULT true,
    ADD COLUMN context_pack_hash text,
    ADD COLUMN context_reduction jsonb,
    ADD COLUMN resolution_decision text,
    ADD COLUMN resolved_by text,
    ADD COLUMN resolved_at timestamptz;

-- Missing usage is recorded as missing, never as a zero that reconciles. An attempt
-- whose provider reported no usage carries no token counts at all.
ALTER TABLE attempt ADD CONSTRAINT attempt_missing_usage_has_no_tokens CHECK (
    usage_available OR (tokens_in = 0 AND tokens_out = 0));

-- An ambiguous attempt is closed work waiting on a decision, not a running call.
ALTER TABLE attempt ADD CONSTRAINT attempt_ambiguous_is_closed CHECK (
    status <> 'ambiguous' OR finished_at IS NOT NULL);

-- A manual resolution is written once, with who and when, and is never rewritten.
CREATE OR REPLACE FUNCTION attempt_resolution_once() RETURNS trigger AS $$
BEGIN
    IF OLD.resolution_decision IS NOT NULL
       AND NEW.resolution_decision IS DISTINCT FROM OLD.resolution_decision THEN
        RAISE EXCEPTION 'an attempt resolution cannot be rewritten';
    END IF;
    IF NEW.resolution_decision IS NOT NULL
       AND (NEW.resolved_by IS NULL OR NEW.resolved_at IS NULL) THEN
        RAISE EXCEPTION 'a resolution needs who decided and when';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER attempt_resolution_once_trigger
    BEFORE UPDATE ON attempt
    FOR EACH ROW EXECUTE FUNCTION attempt_resolution_once();

-- Terms history: one row per review, immutable once written, superseded by a later
-- row rather than edited.
CREATE TABLE provider_terms (
    id uuid PRIMARY KEY,
    provider_id text NOT NULL REFERENCES provider(id),
    terms_url text NOT NULL,
    reviewed_on date NOT NULL,
    reviewed_by text NOT NULL,
    allowed_data_classes data_class[] NOT NULL,
    training_terms text NOT NULL,
    retention_terms text NOT NULL,
    quota_terms text NOT NULL,
    record_path text NOT NULL,
    record_commit text NOT NULL,
    record_sha256 text NOT NULL,
    superseded_on date
);

CREATE UNIQUE INDEX provider_terms_one_current
    ON provider_terms (provider_id) WHERE superseded_on IS NULL;

CREATE OR REPLACE FUNCTION provider_terms_immutable() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'a terms review is history and cannot be deleted';
    END IF;
    IF NEW.id <> OLD.id
       OR NEW.provider_id <> OLD.provider_id
       OR NEW.terms_url <> OLD.terms_url
       OR NEW.reviewed_on <> OLD.reviewed_on
       OR NEW.reviewed_by <> OLD.reviewed_by
       OR NEW.allowed_data_classes <> OLD.allowed_data_classes
       OR NEW.training_terms <> OLD.training_terms
       OR NEW.retention_terms <> OLD.retention_terms
       OR NEW.quota_terms <> OLD.quota_terms
       OR NEW.record_path <> OLD.record_path
       OR NEW.record_commit <> OLD.record_commit
       OR NEW.record_sha256 <> OLD.record_sha256 THEN
        RAISE EXCEPTION 'a terms review is history: only superseded_on may change';
    END IF;
    IF OLD.superseded_on IS NOT NULL
       AND NEW.superseded_on IS DISTINCT FROM OLD.superseded_on THEN
        RAISE EXCEPTION 'a superseded terms review cannot be superseded again';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER provider_terms_immutable_trigger
    BEFORE UPDATE OR DELETE ON provider_terms
    FOR EACH ROW EXECUTE FUNCTION provider_terms_immutable();

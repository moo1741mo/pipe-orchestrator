DROP TRIGGER IF EXISTS attempt_provenance_immutable_trigger ON attempt;
DROP FUNCTION IF EXISTS attempt_provenance_immutable();

ALTER TABLE attempt DROP CONSTRAINT IF EXISTS attempt_completed_has_serving_model;
ALTER TABLE attempt DROP CONSTRAINT IF EXISTS attempt_deviation_matches_ids;
ALTER TABLE attempt DROP CONSTRAINT IF EXISTS attempt_serving_transport_known;
ALTER TABLE attempt DROP CONSTRAINT IF EXISTS attempt_serving_pair_together;
ALTER TABLE attempt DROP CONSTRAINT IF EXISTS attempt_pinned_pair_together;

ALTER TABLE attempt
    DROP COLUMN IF EXISTS serving_transport,
    DROP COLUMN IF EXISTS pin_revision,
    DROP COLUMN IF EXISTS deviation_reason,
    DROP COLUMN IF EXISTS serving_provider_id,
    DROP COLUMN IF EXISTS serving_model_id,
    DROP COLUMN IF EXISTS pinned_provider_id,
    DROP COLUMN IF EXISTS pinned_model_id;

ALTER TABLE attempt RENAME COLUMN is_deviation TO deviation;

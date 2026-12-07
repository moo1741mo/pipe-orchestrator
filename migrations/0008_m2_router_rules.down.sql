-- Reversal of 0008: the router's columns, constraints and terms history.
-- The enum values added in 0007 are removed by 0007's own down file.

DROP TRIGGER provider_terms_immutable_trigger ON provider_terms;
DROP FUNCTION provider_terms_immutable();
DROP TABLE provider_terms;
DROP TRIGGER attempt_resolution_once_trigger ON attempt;
DROP FUNCTION attempt_resolution_once();

ALTER TABLE attempt DROP CONSTRAINT attempt_missing_usage_has_no_tokens;
ALTER TABLE attempt DROP CONSTRAINT attempt_ambiguous_is_closed;
ALTER TABLE attempt
    DROP COLUMN provider_request_id,
    DROP COLUMN tokens_estimated_in,
    DROP COLUMN tokens_estimated_out,
    DROP COLUMN usage_available,
    DROP COLUMN context_pack_hash,
    DROP COLUMN context_reduction,
    DROP COLUMN resolution_decision,
    DROP COLUMN resolved_by,
    DROP COLUMN resolved_at;


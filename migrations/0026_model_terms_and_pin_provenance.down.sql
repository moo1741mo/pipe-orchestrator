DROP TRIGGER IF EXISTS stage_model_pin_reprovenance ON stage_model_pin;
DROP FUNCTION IF EXISTS check_pin_reprovenance();

ALTER TABLE stage_model_pin DROP CONSTRAINT IF EXISTS stage_model_pin_provenance;
ALTER TABLE stage_model_pin DROP COLUMN IF EXISTS basis;
ALTER TABLE stage_model_pin DROP COLUMN IF EXISTS record_path;

ALTER TABLE model_registry DROP COLUMN IF EXISTS terms_checked_on;
ALTER TABLE model_registry DROP COLUMN IF EXISTS terms_source;
ALTER TABLE model_registry DROP COLUMN IF EXISTS terms_reference;

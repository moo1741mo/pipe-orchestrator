ALTER TABLE stage_model_pin DROP CONSTRAINT stage_model_pin_dated;
ALTER TABLE stage_model_pin
    DROP COLUMN pinned_on,
    DROP COLUMN pinned_by,
    DROP COLUMN capabilities;
ALTER TABLE model_registry DROP COLUMN capabilities;

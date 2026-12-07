-- M2 step 3: a pin records when it was made, who made it and what it requires of the model.
--
-- pinned_on is nullable for rows that predate this migration, but the CHECK is added NOT VALID:
-- existing rows are exempt, and every row inserted from here on must carry a date. A pin with
-- no date cannot be inserted, and a pin that has no date is refused at run time as well.

ALTER TABLE model_registry
    ADD COLUMN capabilities text[] NOT NULL DEFAULT '{}';

ALTER TABLE stage_model_pin
    ADD COLUMN pinned_on date,
    ADD COLUMN pinned_by text NOT NULL DEFAULT 'registry-seed',
    ADD COLUMN capabilities text[] NOT NULL DEFAULT '{}';

ALTER TABLE stage_model_pin
    ADD CONSTRAINT stage_model_pin_dated CHECK (pinned_on IS NOT NULL) NOT VALID;

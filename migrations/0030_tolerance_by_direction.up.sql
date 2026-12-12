-- The tolerance is two numbers with two provenances, so it is two rows, not two columns.
--
-- The settled decision (docs/m2-reconciliation.md section 4, 2026-12-11) is 10 percent on input
-- estimates and 5 percent on output tokens, judged separately. Two columns would force one row's
-- source, measured_from_run and set_on onto both numbers, and the row would then lie about one of
-- them; the two will be measured at different times. The table already versions by set_on with
-- newest-wins, so per-direction history is free, and a direction column extends later to a per-tier
-- or per-provider dimension without touching the value columns.
--
-- The 15.00 row stays as history: it is what the tree carried, and a record that deletes its own
-- past cannot be read.
ALTER TABLE quota_tolerance
    ADD COLUMN direction text NOT NULL DEFAULT 'output'
        CHECK (direction IN ('input', 'output'));

INSERT INTO quota_tolerance (id, tolerance_pct, source, measured_from_run, set_on, direction)
VALUES ('initial-input', 10.00, 'proposal', NULL, '2026-12-11', 'input'),
       ('initial-output', 5.00, 'proposal', NULL, '2026-12-11', 'output');

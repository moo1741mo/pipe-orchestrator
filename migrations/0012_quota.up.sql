-- M2 step 5: quota accounting.
--
-- The tolerance is a proposal until a measurement sets it, and a measured tolerance has to name
-- the run it came from: a number without its run is a number nobody can check.
CREATE TABLE quota_tolerance (
    id text PRIMARY KEY,
    tolerance_pct numeric(5, 2) NOT NULL CHECK (tolerance_pct >= 0 AND tolerance_pct <= 100),
    source text NOT NULL CHECK (source IN ('proposal', 'measured')),
    measured_from_run text,
    set_on date NOT NULL,
    CONSTRAINT quota_tolerance_measured_names_its_run CHECK (
        source <> 'measured' OR measured_from_run IS NOT NULL)
);

INSERT INTO quota_tolerance (id, tolerance_pct, source, measured_from_run, set_on)
VALUES ('initial', 15.00, 'proposal', NULL, '2026-12-07');

-- An estimate is held while a call is in flight. It is not the usage the provider reports
-- afterwards, and the two never share a column: reserved falls back to zero when the call
-- settles, used only ever moves by what the provider reported.
ALTER TABLE quota_state ADD COLUMN reserved int NOT NULL DEFAULT 0 CHECK (reserved >= 0);

ALTER TABLE quota_state ADD CONSTRAINT quota_state_never_over_limit
    CHECK ("limit" IS NULL OR used + reserved <= "limit");

-- The correction a cut completion earns, and the attempt that is its retry.
--
-- A completion cut at the budget reports what it spent thinking, which is the one measurement that
-- says how much room the call actually needed. corrected_completion is the ask computed from it
-- (answer + observed reasoning + margin) when that ask still fits under the ceiling; retry_of names
-- the attempt a retry answers, so the extra call is its own attempt and the day's spend stays
-- countable rather than hiding inside one row.
ALTER TABLE attempt ADD COLUMN corrected_completion int;
ALTER TABLE attempt ADD COLUMN retry_of text;

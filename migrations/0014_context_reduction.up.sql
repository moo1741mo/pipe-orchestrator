-- M2 step 6, R4-3: a reduced pack is a materially different input, so the attempt carries the
-- pack it was built from and the record of what was removed, summarised and kept.
ALTER TABLE attempt ADD COLUMN pack_hash text;
ALTER TABLE attempt ADD COLUMN reduction_record jsonb;

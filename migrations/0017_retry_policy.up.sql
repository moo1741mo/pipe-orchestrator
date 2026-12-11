-- M2 step 6, R9-7: whether a stage may be retried on its own is a recorded decision, not a phrase
-- a reader greps out of the reason. "scheduled" means a retry is due at next_attempt_at; "held"
-- means nothing retries this stage automatically and a person decides. NULL is a row written before
-- this column existed.
ALTER TABLE stage ADD COLUMN retry_policy text;
ALTER TABLE attempt ADD COLUMN retry_policy text;

-- The ceiling a 413 measured, kept so the retry can rebuild the request at that size instead of
-- re-sending the same oversized body and being refused again.
ALTER TABLE attempt ADD COLUMN shrink_to int;

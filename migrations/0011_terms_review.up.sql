-- M2 step 4: a terms review is a draft until the owner's review is recorded against it.
-- The row already carries what was read; these two columns carry who reviewed it and where
-- that review is recorded, and the terms gate refuses a provider without them.

ALTER TABLE provider_terms
    ADD COLUMN owner_review_ref text,
    ADD COLUMN owner_reviewed_on date;

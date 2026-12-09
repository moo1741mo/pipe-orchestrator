-- What a reasoning model spent thinking, and the headroom the caller added for it.
--
-- The two columns belong on the same row because they are the same question asked twice: what did
-- we assume the thinking would cost, and what did the provider report it cost. The headroom column
-- is the assumption in force when the call was made; the tokens column is the observation, absent
-- when the provider did not say. Neither is a quota counter: the completion budget already covers
-- both, and these are what lets a later call replace the constant with a measured percentile.
ALTER TABLE attempt ADD COLUMN reasoning_tokens int;
ALTER TABLE attempt ADD COLUMN reasoning_headroom int;

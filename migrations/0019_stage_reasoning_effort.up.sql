-- M2 step 6, R9-10: how hard a reasoning model thinks is a stage decision, like which model it uses.
--
-- gpt-oss models accept reasoning_effort of low, medium and high, and medium is the default, so
-- every call today thinks at medium. A checklist stage does not need that depth, and the thinking
-- is paid for out of the same completion budget as the answer, so pinning a stage's effort is the
-- cheapest prompt room available. An unsupported value is refused here rather than sent: the
-- provider answers it with a 400, and a 400 costs a call to learn what the registry already knows.
ALTER TABLE stage_def ADD COLUMN reasoning_effort text;

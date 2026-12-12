-- A task is measured more than once, so the table can show whether a model is stable rather than
-- only how it averaged. Two runs that disagree are the signal that a model is not safe to pin, and
-- an average of the two hides exactly that.
--
-- run_index is the run within a day, starting at 1. The uniqueness moves with it: the same model may
-- measure the same task twice on one day, and may not measure it twice in the same run.
ALTER TABLE bakeoff_result ADD COLUMN run_index smallint NOT NULL DEFAULT 1
    CHECK (run_index >= 1);

ALTER TABLE bakeoff_result DROP CONSTRAINT bakeoff_result_model_id_task_measured_on_key;

ALTER TABLE bakeoff_result
    ADD CONSTRAINT bakeoff_result_run_key UNIQUE (model_id, task, measured_on, run_index);

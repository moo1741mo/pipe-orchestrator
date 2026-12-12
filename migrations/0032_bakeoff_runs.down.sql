ALTER TABLE bakeoff_result DROP CONSTRAINT bakeoff_result_run_key;
ALTER TABLE bakeoff_result
    ADD CONSTRAINT bakeoff_result_model_id_task_measured_on_key
    UNIQUE (model_id, task, measured_on);
ALTER TABLE bakeoff_result DROP COLUMN run_index;

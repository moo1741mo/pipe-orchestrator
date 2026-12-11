# Golden review bundles

These files are compared by
`tests/test_bundles_and_review.py::test_every_stage_bundle_matches_its_golden_file`.

Two lines are masked out of that comparison on both sides, because their values are
properties of the tree and of the evidence rather than of the format: `source_tree:` and
`live_validation:`. They are held by
`test_the_header_reads_the_tree_from_the_gate_rows` and
`test_the_header_states_that_replay_evidence_is_not_a_validation`, which read a live bundle
and compare the lines to a measurement taken at test time.

The files were regenerated on the local pin slots, with no live-provider flag, by
`scripts/update_goldens.py`. `test_the_goldens_regenerate_on_the_local_slots` re-runs that
regeneration into a temporary directory and compares the result to these files, so a
regeneration that stops reproducing them fails a test rather than a reviewer's reading.

The `source_tree:` digest in each file is the tree as it stood when the regeneration ran,
which is not the commit that lands the file. That is one reason the line is masked: it is a
true record of the run, not a value a golden file can be pinned to. Do not hand-edit these
files.

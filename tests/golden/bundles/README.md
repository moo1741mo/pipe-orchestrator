# Golden review bundles

These files are compared by
`tests/test_bundles_and_review.py::test_every_stage_bundle_matches_its_golden_file`.

Two lines are masked out of that comparison on both sides, because their values are
properties of the tree and of the evidence rather than of the format: `source_tree:` and
`live_validation:`. They are held by
`test_the_header_reads_the_tree_from_the_gate_rows` and
`test_the_header_states_that_replay_evidence_is_not_a_validation`, which read a live bundle
and compare the lines to a measurement taken at test time.

Because of that masking, the files below still carry a `source_tree: <none recorded>` line
that the code no longer produces. It is stale, it is recorded as stale in the branch notes,
and it closes by itself the first time a legitimate regeneration runs. Do not hand-edit
these files and do not regenerate them by setting PIPE_ALLOW_LIVE_PROVIDER=1.

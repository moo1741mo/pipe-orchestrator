"""pipe -- release 1 orchestrator core (plan sections 2.4 to 2.7).

Agents are stubs in this milestone (M1). Everything around them is real: the
Postgres data model, the stage state machine, the content-addressed artifact
store, derived_from edges and invalidation, gate results and findings, review
bundles, approvals bound to a bundle hash, protected-path enforcement, the
repair brief and the append-only event log.
"""

PIPELINE_VERSION = "0.1.0"
__version__ = PIPELINE_VERSION

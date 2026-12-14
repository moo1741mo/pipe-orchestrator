"""The production plan assembly refuses what it cannot prove, and the refusals are the point.

These tests need no sandbox, which is deliberate: the conditions they cover are about what the assembly is
allowed to read, and those can be proven without launching a producer. The two that matter most are the
ones v1.6 named: a stage may not read an unapproved predecessor, and the read is scoped to the project, so
one project's stage cannot be planned from another project's artifacts.
"""
from __future__ import annotations

import pytest

from pipe import artifacts, gate_plans, projects, stage_gates


def test_a_stage_with_no_artifact_is_refused_rather_than_planned(conn, store, project):
    stage = projects.stage_row(conn, project['id'], 'requirements')
    with pytest.raises(gate_plans.PlanRefused, match='has produced no artifact'):
        gate_plans.plan_for_attempt(conn, store, stage, tool_version='python 3.10.12')


def test_a_stage_may_not_read_an_unapproved_predecessor(conn, store, project):
    """The design stage refuses while requirements is not approved, and says which state it found."""
    stage = projects.stage_row(conn, project['id'], 'design')
    with pytest.raises(gate_plans.PlanRefused, match='not approved'):
        gate_plans.plan_for_attempt(conn, store, stage, tool_version='python 3.10.12')


def test_the_read_is_scoped_to_the_project(conn, store, project, monkeypatch):
    """A row from another project is refused even if a query were to return it.

    The real query is scoped by project_id, so this guards the second line of defence: the assembly checks
    the row's project rather than trusting the query, because the store is shared and the failure would be
    a silent cross-project read rather than a loud one.
    """
    other = projects.create_project(conn, name='another-project', data_class='synthetic',
                                    frontend_pack_id='frontend-react', backend_pack_id='backend-node')
    stage = {**projects.stage_row(conn, project['id'], 'design'), 'state': 'ready'}
    row = {'logical_name': 'prd.json', 'id': 'version-from-another-project', 'content_hash': 'deadbeef',
           'storage_ref': 'store:00/deadbeef', 'project_id': other['id'], 'stage_ord': 1}
    monkeypatch.setattr(artifacts, 'latest_project_versions', lambda *a, **k: [row])
    real_q1 = gate_plans.db.q1

    def q1(connection, sql, params=()):  # type: ignore[no-untyped-def]
        result = real_q1(connection, sql, params)
        if result is not None and 'state' in result:
            return {**result, 'state': 'approved'}
        return result

    monkeypatch.setattr(gate_plans.db, 'q1', q1)
    with pytest.raises(gate_plans.PlanRefused, match='belongs to another project'):
        gate_plans.plan_for_attempt(conn, store, stage, tool_version='python 3.10.12')


def test_a_plant_must_name_a_file_the_plan_actually_reads(conn, store, project):
    """An override that names nothing in the plan is refused, so a plant cannot be silently inert."""
    stage = projects.stage_row(conn, project['id'], 'requirements')
    override = gate_plans.PlantOverride(path='prd.json', content=b'{}', reason='test plant')
    with pytest.raises(gate_plans.PlanRefused):
        gate_plans.plan_for_attempt(conn, store, stage, tool_version='python 3.10.12', override=override)


def test_the_declared_gate_set_is_still_read_from_the_catalogue():
    """The assembly does not change a gate's rule or the declared set; it only feeds it."""
    requirements = [gate['id'] for gate in stage_gates.declared_gates('requirements')]
    design = [gate['id'] for gate in stage_gates.declared_gates('design')]
    assert requirements[0] == 'G1-01' and len(requirements) == 10
    assert design == ['G2-02', 'G2-03', 'G2-07', 'G2-08', 'G2-09']

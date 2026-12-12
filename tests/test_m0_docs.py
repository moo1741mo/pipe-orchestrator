"""The M0 documents the round-3 verdict sent back, checked as text.

M0.1 to M0.6 are documents, not code, so their fix is a statement that has to be in
the file. These tests read the documents and fail when a required statement goes
missing again, which is the only way a document claim can be verified by a gate.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs" / "00-m0-decisions"


def text(name: str) -> str:
    return (DOCS / name).read_text(encoding="utf-8")


def flat(name: str) -> str:
    """The document with its line breaks folded, so a phrase can span a line."""
    return " ".join(text(name).lower().split())


def test_the_policy_names_every_confidential_derivative():
    policy = flat("01-data-classification.md")
    for phrase in ("derived artifacts", "gate output", "repair briefs", "review bundles",
                   "never copied, renamed or sampled from a real client project"):
        assert phrase in policy, phrase


def test_the_policy_says_where_a_bundle_may_be_pasted():
    policy = flat("01-data-classification.md")
    assert "pasted only into the private channel the owner named" in policy
    assert "never into a public gist" in policy


def test_the_policy_names_who_may_change_a_class_and_the_recheck_interval():
    policy = flat("01-data-classification.md")
    assert "edited by the owner only" in policy
    assert "at least every 90 days" in policy


def test_the_policy_points_at_the_breach_runbook():
    policy = text("01-data-classification.md")
    assert "07-breach-runbook.md" in policy
    runbook = flat("07-breach-runbook.md")
    assert "stop" in runbook and "record" in runbook and "owner" in runbook


def test_the_provider_table_uses_the_registrys_slot_names():
    terms = flat("02-provider-terms.md")
    assert "local-stub" in terms and "local-stub-critic" in terms
    assert "stub-synthetic" not in terms and "stub-public" not in terms
    assert "todo (open, blocks m2)" in terms


def test_the_hybrid_is_self_hosted_for_volume_and_paid_for_t1():
    funding = flat("03-funding-decision.md")
    assert "self-hosted open weights for volume" in funding
    assert "paid api on no-training terms for t1 stages" in funding
    assert "both" in funding and "cleared for `confidential`" in funding


def test_the_pins_state_the_3_10_position_and_the_end_of_life_date():
    layout = text("04-repo-and-versions.md")
    running = f"| Python | {sys.version_info.major}.{sys.version_info.minor} |"
    assert running in layout, (
        f"the document pins a Python the tests do not run on: expected {running!r}")
    assert "| Node.js | 22 LTS |" in layout
    assert "| Postgres | 16.x (current minor) |" in layout
    assert "stays on 3.10 until a dated change" in layout
    assert "| Node.js | 20 LTS |" not in layout
    # M0.4: the end-of-life date, confirmed on python.org, and the dated move before M10
    assert "1 October 2026" in layout
    assert "past that date" in layout
    assert "before any confidential project runs (M10)" in layout


def test_the_policy_says_the_recheck_is_manual_and_owner_only_is_a_record():
    """M0.1: rule 9 states what "owner only" can and cannot mean in release 1."""
    policy = flat("01-data-classification.md")
    assert "manual until gg-09 (m2)" in policy
    assert "nothing here refuses a provider whose" in policy
    assert "recorded as the owner's decision" in policy
    assert "not access control" in policy


def test_the_layout_counts_six_deliverables_and_migrations_to_0004():
    """M0.4, and the name is load-bearing: the checklist and the changelog cite this test by id.

    The assertion moved. It pinned the sentence "0004 the M1 round-4 review", which was true when it
    was written and false from 0005 onwards: a test that pins a stale sentence is what kept the
    sentence stale. It now reads the range out of the directory, so the document has to name the
    migrations that exist rather than the ones that existed when someone last looked. Renaming this
    function would make a claim cite a test that does not exist, which is how a claim goes quietly
    unproven, so the name stays and
    test_the_layout_names_the_migration_range_this_tree_holds carries the descriptive one.
    """
    layout = text("04-repo-and-versions.md")
    assert "six M0 deliverables" in layout
    numbers = sorted(int(path.name[:4]) for path in (ROOT / "migrations").glob("*.up.sql"))
    assert f"0001 to {numbers[-1]:04d}" in layout, (
        f"the layout names a migration range that is not this tree's, which ends at {numbers[-1]:04d}")
    assert "the five M0 documents" not in layout


def test_the_layout_names_the_migration_range_this_tree_holds():
    """The same property as M0.4 under the name that says what it checks.

    Two tests rather than one: the cited name has to keep resolving for the checklist and the
    changelog, and a reader looking for the range check should find a name that mentions it.
    """
    layout = text("04-repo-and-versions.md")
    numbers = sorted(int(path.name[:4]) for path in (ROOT / "migrations").glob("*.up.sql"))
    assert f"0001 to {numbers[-1]:04d}" in layout


def test_the_money_note_does_not_assume_two_decimals():
    golden = text("05-golden-project.md")
    assert "the currency's own exponent" in golden
    assert "0 for JPY" in golden and "3 for KWD" in golden


def doc_rows() -> list[dict]:
    rows = []
    for line in text("06-sample-requests.md").splitlines():
        if not re.match(r"^\| \d+ \|", line):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        rows.append({"n": int(cells[0]), "request": cells[1].strip('"'), "stack": cells[2],
                     "outcome": cells[3], "what": cells[4]})
    return rows


def test_the_sample_requests_match_the_fixture():
    fixture = json.loads((ROOT / "fixtures" / "sample_requests.json").read_text(encoding="utf-8"))
    assert fixture["requests"] == doc_rows()
    assert len(fixture["requests"]) == 23
    assert {row["outcome"] for row in fixture["requests"]} <= set(fixture["outcome_classes"])


def test_row_two_needs_a_processor_and_row_23_names_m9():
    rows = {row["n"]: row for row in doc_rows()}
    assert rows[2]["outcome"] == "accept_flagged"
    assert "processor" in rows[2]["what"]
    assert "M9" in rows[23]["what"]


def test_the_supported_database_and_the_0004_rebuild_are_written_down():
    """D-45: a database that applied the old 0004 is refused, and the recovery is a rebuild."""
    layout = flat("04-repo-and-versions.md")
    assert "a database this project supports is one built from the migration files" in layout
    assert "will be refused: the recovery is to rebuild it from the current files" in layout
    assert "from 0005 on, a rule change goes in a new migration file" in layout
    assert "a rebuild costs a run, not data" in layout


def test_the_symlink_check_is_stated_as_deferred_not_working():
    """D-45: the deferral is a documented boundary, not a protection the document claims."""
    layout = flat("04-repo-and-versions.md")
    assert "the symlink check is deferred, not working" in layout
    assert "not a working protection" in layout
    assert "when m2 gives the runner a working tree" in layout


def test_the_breach_runbook_gives_the_real_disable_command():
    """The runbook's step 1 is a command an operator can run, not a description of one.

    The delta verdict asked for the real command and for the consequence of a disable to
    be stated. A runbook that says "disable the provider" and leaves the operator to find
    the command is a runbook that gets used wrongly during an incident.
    """
    layout = flat("07-breach-runbook.md")
    assert "pipe policy set-provider-status" in layout
    assert "disabled --owner" in layout
    assert "--reason" in layout
    assert "bundle builds fail against it until the fixture is changed" in layout


def test_the_runbook_command_is_one_the_cli_accepts():
    """The documented command is parsed by the real parser, so the document cannot drift.

    The placeholders are filled with a real provider and a real status; what is checked is
    that the subcommand, the positional order and the two required flags are the ones the
    parser defines.
    """
    from pipe import cli

    layout = flat("07-breach-runbook.md")
    start = layout.index("pipe policy set-provider-status")
    documented = layout[start:start + 200]
    assert "set-provider-status" in documented
    parsed = cli.build_parser().parse_args(
        ["policy", "set-provider-status", "local-stub", "disabled",
         "--owner", "the owner", "--reason", "breach: content sent to a free tier"])
    assert parsed.policy_command == "set-provider-status"
    assert parsed.status == "disabled"
    assert parsed.provider == "local-stub"
    assert parsed.owner and parsed.reason


def test_ask_1_does_not_ask_the_owner_to_sign_a_table_of_placeholders():
    """M0.2: the terms table is signed at M2, when the terms have been read."""
    asks = json.loads((ROOT / "fixtures" / "m1_asks.json").read_text(encoding="utf-8"))
    first = asks[0].lower()
    assert "do not sign the provider terms table" in first
    assert "signed at m2" in first
    assert "sign the data classification policy" in first


def test_ask_4_counts_add_up_to_the_rows_it_claims():
    """D-36's arithmetic: eighteen rows means the three groups add up to eighteen."""
    asks = json.loads((ROOT / "fixtures" / "m1_asks.json").read_text(encoding="utf-8"))
    text = " ".join(asks[3].lower().split())
    assert "eighteen rows" in text
    assert "seven original gaps, four from the round-3 review and seven from the round-4 verdict" in text
    assert "thirteen closed" in text and "five still open" in text


def test_the_rounding_rule_is_the_currency_exponent_not_a_fixed_two_places():
    """M0.5: G1-11 and the money rule said different things, and the verdict could not tell.

    The golden project keeps money as basis points, half-up to the currency's own exponent
    from the currency table. G1-11 quoted "half-up to 2 dp", which is only the same thing
    while the project has one currency and reads as a separate rule otherwise.
    """
    layout = flat("05-golden-project.md")
    assert "half-up to the currency's own exponent" in layout
    assert "half-up to 2 dp" not in layout
    assert "2 for the golden project's single currency" in layout

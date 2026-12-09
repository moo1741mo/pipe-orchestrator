# Round 23, section 1: the shard count in the review, corrected

This is a correction to one number in the review, not a disagreement with it. The review said the
baseline and corrective runner records are byte-identical except r4. The records themselves say
three shards differ: r4, r5 and r7. The conclusion the review drew from the comparison does not
depend on the count, and the larger number is the stronger case, because a reused record cannot
report a status it did not have.

The table below is computed now, from the files, with sha256 over the whole record file.

| shard | baseline s (sha256) | corrective r (sha256) | identical |
|---|---|---|---|
| 1 | `760b6d4052532cf6` | `760b6d4052532cf6` | yes |
| 2 | `58afacb5e8dfc337` | `58afacb5e8dfc337` | yes |
| 3 | `713e7d7cc5824237` | `713e7d7cc5824237` | yes |
| 4 | `a8130fb9fe1af46c` | `1bcced09a1f1bea5` | no |
| 5 | `3a1ec942c50d7ff9` | `dcfe209f966101a4` | no |
| 6 | `ad66e377842ff01f` | `ad66e377842ff01f` | yes |
| 7 | `6c63169c79660147` | `69d9f3bd61ee73fa` | no |
| 8 | `8b5c604d75ce78e5` | `8b5c604d75ce78e5` | yes |

Identical: r1, r2, r3, r6, r8.
Differing: r4, r5, r7.

## Section 2: r1-r3 provenance, as a section rather than a reference

The artifact `var/runs/ck76/r1-r3-provenance.json` answers whether r1-r3 were freshly executed on
583e9a4 or reused from the baseline, and it is reproduced here as part of this package rather than
cited. Its own hash:

    sha256 3bcadebe1b9823f5dbfeace293dc879b98a44bcacb5b1b41bf16de596b016205

Its answer: executed, twice, and the byte equality in five of the eight shards is a property of the
record format rather than evidence of reuse. A record line holds the mutant's identity (name, label,
byte span), the mutation text and the verdict; nothing in it is a timestamp, a run id or a duration,
so the same mutants killed in the same shard order serialise to the same bytes. The decisive part is
which shards differ: the three that differ are exactly the three that held the four survivors, and the
differing lines are exactly those survivors changing from survived to killed. A reused baseline record
cannot report a status it did not have.

Its limits are part of the section, not a footnote: the comparison artifact alone does not establish
fresh execution, which is why the argument rests on the differing statuses and on the record format's
having no run-varying field.

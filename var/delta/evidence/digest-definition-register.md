Source-tree digest provenance register
version-controlled register of the seven digests recorded before the definition was versioned
written 2026-12-08, leg: digest definition closure (D-50)

WHAT THIS REGISTER IS FOR
Recomputing a digest proves it is reproducible. It does not prove that the record which first
carried it named the rule that produced it. This register keeps those two facts apart: every
digest below was recorded contemporaneously as a value, and every definition identifier in
the last column is a reconstruction made after the fact, by recomputation under the frozen
legacy definition. None of the original records named a definition, because no definition had
a name when they were written.

HOW EACH FIELD WAS OBTAINED
- recorded digest: read from the evidence commit's var/m1ev/evidence.json source_tree_hash.
- evidence commit: the first commit whose committed var/m1ev/evidence.json carries the digest.
- source commit: the source_commit that same evidence file recorded, which is the commit the
  gates actually ran on; it is not the evidence commit, because evidence is committed after.
- definition identifier: v1-legacy, assigned by this leg. Reconstructed, not contemporaneous.
- recomputation: the digest recomputed from a throwaway git worktree at the source commit and
  again at the evidence commit, using the frozen legacy definition.

THE SEVEN DIGESTS

recorded digest   aa70ba97e9fef0504e568f7224fa4c6138c3e5a2dbe44d69bd64aab23a15620c
  evidence commit   22c6917  evidence: 29 gates green on the context-budget tree aa70ba97 (commit 6007454)
  source commit     6007454  (the commit the evidence says the gates ran on)
  gates in evidence 29
  definition id     v1-legacy  [RECONSTRUCTED after the fact]
  recorded contemporaneously with a definition?  NO - the evidence record carries no
                    definition field: source_definition absent
  recomputed from   6007454 -> aa70ba97e9fef050  match: true
  recomputed from   22c6917 -> same value  match: true
  same tree under v2-workflows (contrast only, not a replacement): fdd990f33a22806b
  records that mention it and the commit that first carried the mention:
    var/m1ev/evidence.json  (first at 22c6917)
    var/delta/evidence/m2-step8-closure.txt  (first at ac54113)
    var/delta/evidence/hosted-ci-inspection-leg4f.txt  (first at 527d19b)

recorded digest   ef746a797bd010976779bee54ec544e37e34f3dac85512593c58ca3911f2c37c
  evidence commit   b4f51ad  evidence: 29 gates green on the hosted-lint tree ef746a79 (commit 8046bc6)
  source commit     8046bc6  (the commit the evidence says the gates ran on)
  gates in evidence 29
  definition id     v1-legacy  [RECONSTRUCTED after the fact]
  recorded contemporaneously with a definition?  NO - the evidence record carries no
                    definition field: source_definition absent
  recomputed from   8046bc6 -> ef746a797bd01097  match: true
  recomputed from   b4f51ad -> same value  match: true
  same tree under v2-workflows (contrast only, not a replacement): a4809c357adc86cb
  records that mention it and the commit that first carried the mention:
    var/m1ev/evidence.json  (first at b4f51ad)

recorded digest   f6f8e955e7fa8e0fc9e4aca4a41c0977565940fb64f17b9416814beb375dc148
  evidence commit   6334ef4  evidence: 29 gates green on the leg 4g fix tree f6f8e955 (commit bfd7649)
  source commit     bfd7649  (the commit the evidence says the gates ran on)
  gates in evidence 29
  definition id     v1-legacy  [RECONSTRUCTED after the fact]
  recorded contemporaneously with a definition?  NO - the evidence record carries no
                    definition field: source_definition absent
  recomputed from   bfd7649 -> f6f8e955e7fa8e0f  match: true
  recomputed from   6334ef4 -> same value  match: true
  same tree under v2-workflows (contrast only, not a replacement): f1563eb28363d957
  records that mention it and the commit that first carried the mention:
    var/m1ev/evidence.json  (first at 6334ef4)
    var/delta/evidence/m2-leg4g-closure.txt  (first at 22b2da6)

recorded digest   14a6b098cce67d862622e78e7c934c2e92096420aa35c44b26d09dd10a20bd42
  evidence commit   c050c67  evidence: 29 gates green on the workflow-validator tree 14a6b098 (commit d8cde48)
  source commit     d8cde48  (the commit the evidence says the gates ran on)
  gates in evidence 29
  definition id     v1-legacy  [RECONSTRUCTED after the fact]
  recorded contemporaneously with a definition?  NO - the evidence record carries no
                    definition field: source_definition absent
  recomputed from   d8cde48 -> 14a6b098cce67d86  match: true
  recomputed from   c050c67 -> same value  match: true
  same tree under v2-workflows (contrast only, not a replacement): ea75040b25849e15
  records that mention it and the commit that first carried the mention:
    var/m1ev/evidence.json  (first at c050c67)

recorded digest   e9867b1cb2da20b1d13084c8f3d8408339b96df85333585f042406f8a7ff8c1c
  evidence commit   772030d  evidence: leg 4 29-gate battery on e9867b1c
  source commit     6b6eece  (the commit the evidence says the gates ran on)
  gates in evidence 29
  definition id     v1-legacy  [RECONSTRUCTED after the fact]
  recorded contemporaneously with a definition?  NO - the evidence record carries no
                    definition field: source_definition absent
  recomputed from   6b6eece -> e9867b1cb2da20b1  match: true
  recomputed from   772030d -> same value  match: true
  same tree under v2-workflows (contrast only, not a replacement): 797bea6e157b823f
  records that mention it and the commit that first carried the mention:
    var/m1ev/evidence.json  (first at 772030d)
    var/runs/20261207T224146Z-battery-m2-step7-leg4-c-final-e9867b1c/run.json  (first at db7f75f)

recorded digest   3c0bf65470af1362b425ad63542ed103ad0e0c52982768be0a7adbcfbc59a909
  evidence commit   92a1069  evidence: leg 4d 29-gate battery on 3c0bf654
  source commit     1d9a31c  (the commit the evidence says the gates ran on)
  gates in evidence 29
  definition id     v1-legacy  [RECONSTRUCTED after the fact]
  recorded contemporaneously with a definition?  NO - the evidence record carries no
                    definition field: source_definition absent
  recomputed from   1d9a31c -> 3c0bf65470af1362  match: true
  recomputed from   92a1069 -> same value  match: true
  same tree under v2-workflows (contrast only, not a replacement): 6f18233ee212c4ba
  records that mention it and the commit that first carried the mention:
    var/m1ev/evidence.json  (first at 92a1069)
    var/runs/20261207T231208Z-battery-m2-step7-leg4d-3-3c0bf654/run.json  (first at 34b9133)

recorded digest   21d7e171f394226dbec71a26d8beb416e59675795368035cd1ded2d01a77ddc6
  evidence commit   95b4d83  leg 4g: record 29-gate battery evidence on tree 21d7e17
  source commit     e6f3520  (the commit the evidence says the gates ran on)
  gates in evidence 29
  definition id     v1-legacy  [RECONSTRUCTED after the fact]
  recorded contemporaneously with a definition?  NO - the evidence record carries no
                    definition field: source_definition absent
  recomputed from   e6f3520 -> 21d7e171f394226d  match: true
  recomputed from   95b4d83 -> same value  match: true
  same tree under v2-workflows (contrast only, not a replacement): 9b328e9aa7c39b0b
  records that mention it and the commit that first carried the mention:
    var/m1ev/evidence.json  (first at 95b4d83)
    var/delta/evidence/m2-leg4g-closure.txt  (first at 22b2da6)

WHAT THE REGISTER SHOWS
- Every one of the seven digests is reproducible from the commit its own evidence names, and
  from the evidence commit. Two independent checkouts agree with the recorded value.
- None of the seven was recorded with a definition identifier. The identifier v1-legacy is a
  reconstruction of this leg, and is labelled as such wherever it appears. No earlier record
  is edited to make it look as though it always said so.
- The v2 values listed for contrast are different measurements of the same trees, not
  corrections. A reader who needs the scope of a recorded hash reads the definition named
  here and in docs/00-m0-decisions/10-digest-definition-versions.md.

SCOPE NOTE
This register lives under var/, which is outside the measured set of both digest definitions.
Committing or pushing it therefore does not move any digest, and a digest can name a record
that names the digest without a self-reference problem.

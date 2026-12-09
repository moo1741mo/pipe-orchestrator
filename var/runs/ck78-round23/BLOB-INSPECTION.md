# The historical bundle and evidence blob inspection

Open obligation this closes: the package has carried, since round 22, that while the PostgreSQL
historical blob inspection is open no historical bundle may be described as secret-free or cleared
for distribution. This is the inspection. It was run read-only, outside the source tree, with no
change to any tracked file, so the tree stays `d3d0b6fefecc5e1d545f4f81d599183b452ccfccbbc4fa7ab4091f24d3751ccd`.

## What was searched

Two corpora.

**Text artifacts**, 121 files, 4.63 MB: the review bundles under `docs/`, the delta bundle
`var/delta/m1-delta-bundle.txt`, the evidence JSONs under `var/m1ev/`, `var/delta/` and
`var/runs/*/evidence.json`, and the gate-r4 bundle under `var/runs/20261207T183100Z-bundle-0ed5446a/`.
These are the artifacts that would actually be distributed.

**Storage**, 1.52 GB of PostgreSQL data directories across 21 directories: `var/pg`, the three
databases under `var/m1ev/`, and the seventeen per-run databases under `var/runs/`. These are scanned
at the storage level rather than decoded, because starting a server on a historical data directory
would modify the evidence it is meant to inspect.

Twelve pattern families, each named so a reader can judge the coverage rather than trust a verdict:
AWS access key ids, AWS secret access keys, PEM private key headers, JWTs, DSNs with embedded
credentials, bearer tokens, GitHub tokens, Slack tokens, OpenAI and Anthropic key shapes, Groq key
shapes, Google API keys, and generic `key/secret/token/password = <value>` assignments.

## What it found

**Text artifacts: two hits, both the same identifier, both false positives.** In
`var/runs/20261207T183100Z-bundle-0ed5446a/m1_gate-r4.bundle.txt` at lines 9947 and 10106 the generic
assignment family matched `secret = projects.create_project(`. The matched text is an identifier, not
a credential: it resolves in `src/pipe/projects.py:21` as the definition of `create_project`, and
appears at `src/pipe/cli.py:255` and `src/pipe/selfbundle.py:207` as calls. The keyword that matched
is a local variable named `secret` holding a project object. No other family matched in any of the
121 files.

**Storage: no hits.** Zero matches across the 1.52 GB of data directories for the seven
high-signal families that survive storage encoding (AWS key ids, PEM headers, Anthropic, Groq, GitHub,
Slack and Google key shapes).

## Limits, stated rather than buried

This is a pattern scan. It establishes what it found; it does not prove absence.

- A blob stored compressed or TOASTed will not match a plaintext pattern, and the storage-level scan
  cannot see inside it.
- A credential in a shape none of the twelve families models would not be found.
- The text scan sees the artifacts as files; a secret encoded rather than written plainly (base64 in
  a field that is not a key, for instance) is not modelled.
- The storage scan is not a substitute for decoding the database and reading the bundle rows. Doing
  that safely needs a read-only snapshot, which this run did not create.

So the honest sentence the package can now carry is: the twelve families above were searched across
121 text artifacts and 1.52 GB of database storage, the only hits were two
occurrences of a variable name that resolves to a function definition, and no plaintext credential of
a modelled shape was found. That is not the same sentence as "the bundles are secret-free", and the
package should not print that one.

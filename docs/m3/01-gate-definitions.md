# M3 gate definitions, version 1

Issued 12 December 2026 by the reviewer. Re-issued with the three rulings of 13 December folded in.
This file is the canonical definition. `docs/m3/02-prototype-review.md` is a status report against it, not a definition.
Any change to a row goes through main and comes back to the reviewer, as with M2's gate set.

## Ruling 1: sandbox limits are per-process

M3-SANDBOX proves four things and no more: no network reachable from inside, proved from the network side by a decoded destination list rather than a log line; a wall-clock timeout that kills and classifies; CPU and address-space limits that are enforced, shown by a process that dies rather than a value that is printed; and no descendant surviving the gate. The row must say per-process in its own text.

Aggregate accounting is not part of M3 and must never be counted as if it were. A forking tool can exceed the sum of per-process limits and that is a real hole, so it is tracked, not hidden: aggregate enforcement becomes a requirement the first time a pack not built in-house runs on shared infrastructure, and until then the row prints what it enforces and what it does not. Closing it earlier with delegated cgroup v2 is welcome and would strengthen the row, but is not a condition of certification.

## Ruling 2: SARIF is fixture-only

Fixture-only is acceptable on three conditions. The row says fixture-only in its own text, not in a footnote. The certification output carries the same label, so anyone reading the certification record sees that SARIF was proved on a fixture and not on a producer. And the row flips the moment a gate command in the signed catalog is declared with the SARIF parser: at that instant M3-PARSERS fails until a real producer's output is captured natively, because a parser with a producer is integration and a parser without one is a parser.

No pinned producer is named today, because none exists in the stack and naming one would mean adding a tool to the pipeline to feed a parser, which is backwards. The honest route to a real producer is a gate command that emits SARIF, not a converter that translates another tool's output.

## Ruling 3: manifest and contract shape, version 1

Version 1, strict, refuses rather than tolerates.

Top level, all required, unknown top-level keys refused: `manifest_version` (integer, must be 1), `pack` {id, version, kind}, `provides`, `requires`, `gates`, `contract`.

- `pack.id` is a lower-case stable id, `pack.version` is semver, `kind` is one of `pack` or `tool`.
- `provides`: {stages: [...], templates: [...]}, may be empty, may not be absent.
- `requires`: {packs: [...], tools: [...]}, may be empty, may not be absent. A required pack that is not present refuses at load, naming it.
- `gates`: a list, at least one. Each entry: `id` (unique in the manifest), `version` (positive integer), `stage` (must be a stage the pipeline has), `command` (argv list, never a shell string), `parser` (`sarif`, `junit` or `json`, closed set), `blocking` (must be true in v1; a false refuses rather than being allowed as a weaker gate). Every path named in `command` must resolve inside the pack's declared surface; a command naming anything outside it refuses.
- `contract`: {contract_version (integer, must be 1), export (a path inside the pack that exists), hooks (a subset of the pipeline's known hook set)}. A missing required hook refuses naming the hook. An unknown hook refuses in v1. An exported hook that is not declared is not called, and the certification record shows it as not called.

The manifest is hashed as sha256 over canonical bytes, sorted keys, no whitespace, LF, and that hash is recorded on every `gate_result` the pack produces and in the certification record, so a certification names the exact manifest it certified.

The pipeline's own `gate_def` rows must agree with the manifest on (id, version) for every gate, and a mismatch refuses rather than picking one.

The toy pack carries a second file, `expected.json`, which is the independent expected set: for each planted defect, the gate id, the gate version and the rule id that must catch it. That file is what makes M3-CERT-GATESET possible, because removing a gate has to be detectable against something the manifest does not control. Without it, the harness grades the pack against the pack's own claims.

## The eight rows

### 1. M3-SANDBOX
Proves a gate command runs with no network, with CPU, address-space and wall-clock limits enforced, and that a command reaching for the network is stopped by the sandbox.
Evidence: the decoded destination list from the capture for a planted dialling command; the limits as applied, with a process that dies on each; a sleeping command killed by the timeout and classified error; no descendant alive after the gate. Source: capture plus run tables.
Planted negative: the same command with isolation switched off must make the row red.
Scope: per-process, per ruling 1.

### 2. M3-PARSERS
Proves SARIF, JUnit and JSON output each become findings with severity and fingerprint, and that malformed input is classified rather than dropped.
Evidence: one fixture per format with its hash, findings in and findings out counted and equal, a malformed variant per format classified as a parse error. Source: frozen tree plus a drive.
Planted negative: a fixture whose findings are silently dropped fails the row.
SARIF is fixture-only, per ruling 2.

### 3. M3-FINGERPRINT
Proves a fingerprint is stable across two runs of the same tree and that a round-to-round diff reads correctly.
Evidence: two runs, equal fingerprints; a diff showing one finding added, one removed, one unchanged, with the waiver still on the unchanged one. Source: run tables from two runs plus a drive.
Planted negative: a one-line move leaves the fingerprint unchanged while a different rule on the same line changes it. The fingerprint excludes the tool version, which is recorded beside the finding.

### 4. M3-CRASH
Proves a tool that crashes, times out, or is missing records error and blocks.
Evidence: three rows with exit code, classification and blocking flag, plus a bundle refusing to sign with that row. Source: run tables plus a drive.
Planted negatives: the three cases, plus a fourth, a command that exits zero and prints nothing parseable, which must be error and not pass.

### 5. M3-PACK-MANIFEST
Proves the manifest shape above is enforced at load with the field named.
Evidence: the toy manifest with its hash; three invalid manifests refused, a gate with no command, a stage the pipeline does not have, a required pack not declared, each with the field named in the refusal text. Source: frozen tree plus a drive.
Planted negative: the three refusals are the plants, and the row asserts the refusal text, not the exit code alone.

### 6. M3-PACK-CONTRACT
Proves the pipeline reaches a pack only through its declared interface.
Evidence: a pack missing a required hook refused with the hook named; a pack exporting an extra hook certified with that hook shown as not called. Source: drive plus frozen tree.
Planted negative: the extra hook would change the output if it were called, so the row proves it was not called.

### 7. M3-CERT-DEFECTS
Proves the harness catches the toy pack's three planted defects, each by the gate that should catch it.
Evidence: per defect the gate id and rule that caught it, the finding with its fingerprint, the certification verdict failing; then the same pack with the defects removed certifying. Source: drive plus run tables.
Planted negative: a defect class the gate set cannot see must be named in the row as uncovered, not passed over.

### 8. M3-CERT-GATESET
Proves certification is sensitive to the gate set.
Evidence: the same pack certified with the full set, then with one gate removed and certification failing, naming the missing gate, judged against `expected.json` rather than the manifest. Source: drive plus run tables.
Planted negative: this case is the plant.

## Entry conditions carried from M2

M2 signed on a named tree with its nine rows and the bundle naming its own commit; the terms review and tolerance records not re-opened; the egress allowlist staying empty unless a decision says otherwise; the push guard and the one-writer rule carried over unchanged, which matters more now that the runner executes other people's commands; and no tier claimed anywhere, since nothing in M3 makes a live provider call.

## Opening work M2 hands over

The fallback-under-fault chaos scenario with the deviation flag read from the attempt and the header; the bake-off at or above twenty tasks before any model carries a tier; the strengthened chaos duplicate check if it did not land; and the OpenRouter prompt-logging browser check the first time anything above synthetic or public is proposed for that provider.

## What the reviewer would refuse to carry forward

A row whose numbers are its own input; a row whose evidence is a log line where a capture is possible; a row proved on a fixture while claiming to prove the pipeline unless the row says so in its own text; and a gate set that grows without a change record.

# M3 gate definitions

**version 1.3, 13 December 2026.** Supersedes 1.2 on one sentence of ruling C, the import-path sentence,
and restates the consequence that followed from it. Everything else in 1.2 stands unchanged.

Hashes retained in the record:
1.0 sha256 04f5fc91f76627194b4ced8f00002d93c14217badcdc8d78f126a0a73020dd37
1.1 sha256 0b600c7111f60f9c648630aaa7548f720b8fe705e203e3645aaa7b5e80a8f6e4
1.2 sha256 11cd198a15b60674124e043c68e38b1d0ee8ff31efc5149a7f2ba17a01a1a0f5

This file is the canonical definition. `docs/m3/02-prototype-review.md` is a status report against it, not a definition.
Any change to a row goes through main and comes back to the reviewer, as with M2's gate set.

## Ruling 1: sandbox limits are per-process

M3-SANDBOX proves four things and no more: no network reachable from inside, proved from the network side by a decoded destination list rather than a log line; a wall-clock timeout that kills and classifies; CPU and address-space limits that are enforced, shown by a process that dies rather than a value that is printed; and no descendant surviving the gate. The row must say per-process in its own text.

Aggregate accounting is not part of M3 and must never be counted as if it were. A forking tool can exceed the sum of per-process limits and that is a real hole, so it is tracked, not hidden: aggregate enforcement becomes a requirement the first time a pack not built in-house runs on shared infrastructure, and until then the row prints what it enforces and what it does not. Closing it earlier with delegated cgroup v2 is welcome and would strengthen the row, but is not a condition of certification.

## Ruling 2: SARIF is fixture-only

Fixture-only is acceptable on three conditions. The row says fixture-only in its own text, not in a footnote. The certification output carries the same label, so anyone reading the certification record sees that SARIF was proved on a fixture and not on a producer. And the row flips the moment a gate command in the signed catalog is declared with the SARIF parser: at that instant M3-PARSERS fails until a real producer's output is captured natively, because a parser with a producer is integration and a parser without one is a parser.

No pinned producer is named today, because none exists in the stack and naming one would mean adding a tool to the pipeline to feed a parser, which is backwards. The honest route to a real producer is a gate command that emits SARIF, not a converter that translates another tool's output.

## Ruling 3: manifest and contract shape (manifest_version 1)

Version 1, strict, refuses rather than tolerates.

Top level, all required, unknown top-level keys refused: `manifest_version` (integer, must be 1), `pack` {id, version, kind}, `provides`, `requires`, `gates`, `contract`.

- `pack.id` is a lower-case stable id, `pack.version` is semver, `kind` is one of `pack` or `tool`.
- `provides`: {stages: [...], templates: [...]}, may be empty, may not be absent.
- `requires`: {packs: [...], tools: [...]}, may be empty, may not be absent. A required pack that is not present refuses at load, naming it.
- `gates`: a list, at least one. Each entry: `id` (unique in the manifest), `version` (positive integer), `stage` (must be a stage the pipeline has), `parser` (`sarif`, `junit` or `json`, closed set), `blocking` (must be true in v1; a false refuses rather than being allowed as a weaker gate), and `command`, which is a list of strings whose first element is a path relative to the pack root, not an executable, resolved after realpath and refused unless it stays inside the pack surface, and whose remaining elements are literal arguments passed through unchanged. Absolute first elements, any component equal to `..`, and any entrypoint resolving outside the root by symlink refuse. The runtime is fixed by the runner and is never named by the manifest. See ruling B.
- `contract`: {contract_version (integer, must be 1), export (a path inside the pack that exists), hooks (a non-empty list drawn from the closed v1 set `client_codegen`, `server_stub`, `drift_check`, subject to the per-kind requirement in ruling A, with the export module and `HOOKS` dict as specified there)}. A missing required hook refuses naming the hook. An unknown hook refuses in v1. An exported hook that is not declared is not called, and the certification record shows it as not called.

The manifest is hashed as sha256 over canonical bytes, sorted keys, no whitespace, LF, and that hash is recorded on every `gate_result` the pack produces and in the certification record, so a certification names the exact manifest it certified.

The pipeline's own `gate_def` rows must agree with the manifest on (id, version) for every gate, and a mismatch refuses rather than picking one.

The toy pack carries a second file, `expected.json`, which is the independent expected set: for each planted defect, the gate id, the gate version and the rule id that must catch it. That file is what makes M3-CERT-GATESET possible, because removing a gate has to be detectable against something the manifest does not control. Without it, the harness grades the pack against the pack's own claims.

## Ruling A: the hook and export contract

The known hook set for `contract_version` 1 is exactly three, taken from the registry metadata the pipeline already carries, not invented: `client_codegen`, `server_stub`, `drift_check`. Closed set. An unknown hook refuses.

Required by `kind`:

- `kind: pack` declares at least one producer hook, `client_codegen` or `server_stub`, and must declare `drift_check`. Missing either refuses, naming the missing hook.
- `kind: tool` declares `drift_check` and must not declare a producer hook. A tool claiming `client_codegen` refuses, because a tool is a checker and not a producer.

Export file format: a Python module inside the pack root, named by `contract.export`, declaring a module-level dict `HOOKS` mapping hook name to a callable. The contract check loads that module by explicit file path with `spec_from_file_location` and asserts on its `HOOKS` dict without touching `sys.path`, then asserts: `HOOKS` exists and is a dict; every declared hook is a key in `HOOKS`; every key in `HOOKS` is a declared hook; every value is callable. A declared hook missing from `HOOKS` is the "missing required hook" refusal and names the hook. A callable exported but not declared is not an error and is never called; the certification record lists it as not called, which is what makes M3-PACK-CONTRACT's negative provable.

The toy pack declares: `kind: pack`, `contract_version` 1, `export` "pack.py", `hooks` ["client_codegen", "drift_check"], with both present in `HOOKS` and callable, and its three gates declared separately as gates, not as hooks. Do not conflate the two lists: the toy pack's contract-check, readme-check and config-check are gates, they run as commands, and they are not hooks.

## Ruling B: how a gate entrypoint is launched

The runtime is fixed and reviewed, it is not an argv item the pack controls, and the runner composes the argv.

So `command[0]` is not an executable. It is a path relative to the pack root, it must exist, and after realpath it must still be inside the pack surface. Absolute paths, any component equal to `..`, and any entrypoint that resolves outside the root by symlink refuse. `command[1:]` are literal arguments, passed through unchanged, never interpreted.

The argv the runner actually executes inside the sandbox, for a toy gate whose manifest says `command: ["gates/readme_check.py"]`:

```
/usr/bin/python3 -I -B /work/gates/readme_check.py
```

with the pack mounted read-only at `/work`, cwd `/work`, no `PYTHONPATH`, and no environment inherited from the runner beyond `PATH=/usr/bin:/bin` and `HOME` set to the sandbox scratch. Imports resolve from the entrypoint's own directory, because the interpreter is isolated and `sys.path[0]` is that directory. `-I` so the interpreter ignores `PYTHON*` environment variables and user site, and `-B` so the pack cannot leave bytecode behind. The manifest never names `/usr/bin/python3` and could not, because an absolute first element refuses.

That is also the answer to the fixed-runtime question in the sandbox row: the launcher runs one executable path, and the pack's only freedom is which file inside itself the interpreter opens.

Confinement is a load-time obligation, not a guard obligation, and it is enforced in the manifest loader
before any argv is built: resolve the entrypoint with realpath; refuse unless it is a regular file inside
the pack root; refuse if any component is `..`; refuse an absolute path; refuse a symlink whose target
resolves outside; refuse a symlink chain that ends outside; and refuse a resolved path that is not a `.py`
file. Record the resolved path in the `gate_result` so the evidence shows what actually ran.

The negatives to prove are `../x.py`, `a/../../x.py`, an absolute path, a symlink to outside, a symlink
chain that ends outside, and a directory that is not a file; each must refuse at load, before a sandbox is
created, so a refusal cannot be mistaken for a sandbox finding.

The AST predicate is the second line of defence: full-module equality plus the pack-specific builder
pinning the interpreter, the flags, the `/work` prefix and the absence of any fallback. It is not the
thing that keeps a path inside the pack.


## Ruling C: a pack is executed, never imported for the purpose of calling it

There is one launch path for gates and hooks. The cleared launcher argv is unchanged from 1.0 and
carries no `PYTHONPATH`; the guard pin does not move for this model.

A gate runs its entrypoint:

```
/usr/bin/python3 -I -B /work/gates/readme_check.py <literal args>
```

A hook is called by executing the export module as a script with the hook name as the first argument:

```
/usr/bin/python3 -I -B /work/pack.py drift_check /work/ctx/context.json
```

and `pack.py`'s `__main__` block dispatches through its own `HOOKS` dict.

With `-I` the interpreter also applies `-P`, so the entrypoint's own directory is not placed on
`sys.path` and an adjacent module is not importable by default. An entrypoint that needs siblings adds
its own directory to `sys.path` at the top of its own file; an entrypoint that needs nothing may be a
single self-contained file. Both are permitted. The boundary does not depend on this: only `/usr`
read-only, the pack snapshot at `/work` read-only, a created `/proc` and `/dev`, and scratch exist in
the namespace, so a path added from outside the pack resolves to nothing. The pack is already inside
the trust boundary once it executes, so putting its own directory on its import path grants it no
capability it did not already have.

The contract check is the one place that imports rather than executes, and it does so by explicit file
path with `spec_from_file_location`, never by adding anything to `sys.path`, so it needs no `PYTHONPATH`
either.

The flags decide this, not the version: `-I` implies `-P`, so no implicit script directory is available
on any supported runtime. The interpreter's exact version and the pinned argv are recorded on every
`gate_result`, because together they are what make the import behaviour reproducible.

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

# M3 entry: parser sources and the sandbox boundary

## Parser evidence

The signed M2 source configures pytest JUnit output in `scripts/m1_gates.py`, `scripts/m1_battery_run.py` and `.github/workflows/ci.yml`. The pack catalog and `src/pipe/registry.py` declare parser labels; declaring a parser is not evidence a tool emitted that format. No SARIF producer or SARIF output flag appears in the tracked workflow, scripts, source, Makefile, dependency declarations or catalog. Until a producer is added and its actual output captured, M3-PARSERS must identify SARIF as fixture-only. Keep JUnit's native tool-output proof separate. Count JSON only where a named tool run emitted the exact supplied JSON; use fixture-only labels elsewhere.

## Sandbox experiment to do first

Reuse the hosted capability already exercised by the M2 canary: a Linux user/network namespace using `unshare -rn --fork --kill-child`. This avoids a package mirror for the first toy pack if its commands and dependencies are already installed. The canary demonstrates the network path, not a general gate sandbox: it opens loopback in a test, is not designed to restrict inherited handles or environment, and sets only a parent timeout. The gate runner must use a controlled argument vector and environment, close inherited handles, isolate work files, record exit and limit outcomes, and prove network denial and descendant cleanup on the same hosted job. Host tools and preinstalled dependencies must be named. Do not add a mirror or general egress permission to make a test pass.

Use a hosted capability probe to test CPU, address-space and wall-clock enforcement. A process limit is not an aggregate limit; if the hosted cgroup hierarchy is not delegated, leave aggregate enforcement unproved rather than claim the canary provided it. The local shell exposes cgroup v2 controllers but the cgroup root was not writable. A namespace started locally without a default route; that is feasibility evidence only, not the M3-SANDBOX gate or a claim about mounted files, child cleanup or native enforcement.

## Review order

1. Establish M3-SANDBOX feasibility with a preinstalled harmless command and named limit/cleanup evidence. Keep M3-CRASH paired with it: a tool crash must be recorded and block.
2. Inventory actual formats, then prove M3-PARSERS and M3-FINGERPRINT from clearly labeled captures and fixtures. `src/pipe/gates.py` stores findings using `src/pipe/hashing.py`; the normalizer already drops line/column, but message rewording can change identity.
3. Then verify M3-PACK-MANIFEST and M3-PACK-CONTRACT and exercise M3-CERT-DEFECTS and M3-CERT-GATESET against the toy pack. Do not certify from the names alone.

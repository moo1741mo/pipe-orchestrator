"""Test-only worker processes for the M2 step 7 boundary canary.

Two modes, both launched inside the canary's network namespace:

``serve``  the loopback echo server for scenario 2b. It records every request it answers, so
           "a response was received" is provable from the server's side as well as the worker's.
``dial``   the production routed-call path with the canary fixture: the production adapter's
           prepare/parse, a real ``LiveTransport``, and a test-only substitution of the
           authorization resolver. It writes what happened to a result file, so the test asserts
           on the worker's own account instead of on its own guess.

Nothing in ``src/pipe`` imports this file. It drives the production code; it does not reimplement
any of it.

What ``dial`` proves, exactly: an adapter registered in this process can be driven through a real
``LiveTransport`` under strace in a network namespace, so the transport boundary holds for a
provider key that was not shipped. What it does not prove, and must not be read as proving, is the
row property: it adds that key to ``adapters.IMPLEMENTED`` inside the process, which is a mutation
of a production object, so it says nothing about whether a provider can be switched by changing
registry and activation data alone. ``tests/test_m2_step10_provider_rows.py`` is where the row
property is shown, with two shipped providers and no mutation.
"""
from __future__ import annotations

import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


SUBSTITUTION_RECORD = "test://canary/synthetic-activation-substitution"
SUBSTITUTION_QUOTE = "test-only substitution"
SUBSTITUTION_COMMIT = "canary-substituted"


def synthetic_activation(provider_id: str, activated_on: str) -> Any:
    """The activation object the canary supplies where production supplies none.

    It is marked as a substitution in every field a record would carry: the record path is a test
    scheme, the record hash is zeros, the quoted decision says what it is, and the commit is not a
    commit. Nothing here can be mistaken for an owner's activation, and nothing reads it as one.
    """
    from pipe.activation import Activation

    return Activation(provider=provider_id, activated_on=activated_on,
                      record_path=SUBSTITUTION_RECORD, record_sha256="0" * 64,
                      decision_quote=SUBSTITUTION_QUOTE, commit=SUBSTITUTION_COMMIT)


def substituted_resolver(production: Any, provider_id: str, activated_on: str) -> Any:
    """The canary's only substitution, as narrow as it can be.

    It asks the production resolver first and returns its answer untouched, so any provider the
    committed allowlist does answer for is answered by production. Only where production yields
    nothing, and only for the canary provider, does it supply the activation object a live
    transport needs to exist. It returns no other provider an activation, and it decides nothing
    about eligibility, data class, pin or preconditions: those checks run downstream, unchanged.
    """

    def resolve(requested: str) -> Any:
        found = production(requested)
        if found is not None:
            return found
        if requested != provider_id:
            return None
        return synthetic_activation(provider_id, activated_on)

    return resolve


def serve(port: int, record: Path, ready: Path, payload: str) -> int:
    """Answer every POST with a valid provider-shaped body carrying ``payload``, and record it."""

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_POST(self) -> None:
            length = int(self.headers.get("content-length") or 0)
            body = self.rfile.read(length)
            with record.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps({"method": "POST", "path": self.path, "bytes": len(body),
                                         "at": time.time()}, sort_keys=True) + "\n")
            answer = json.dumps({
                "candidates": [{"content": {"parts": [{"text": json.dumps({"summary": payload})}]},
                                "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 11, "candidatesTokenCount": 7,
                                  "totalTokenCount": 18},
                "responseId": "canary-echo",
            }).encode("utf-8")
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(answer)))
            self.end_headers()
            self.wfile.write(answer)

        def log_message(self, *args: Any) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    ready.write_text(str(os.getpid()), encoding="utf-8")
    server.serve_forever()
    return 0


def dial(config_path: Path) -> int:
    """Run the production routed-call path once, against the canary endpoint."""
    config = json.loads(Path(config_path).read_text(encoding="utf-8"))
    result_path = Path(config["result_path"])
    Path(config["pid_path"]).write_text(str(os.getpid()), encoding="utf-8")
    constructions_before: int | None = None
    result: dict[str, Any] = {
        "pid": os.getpid(),
        "mode": "dial",
        "ok": False,
        "authorization": ("production resolver first; the canary activation is supplied only where "
                          "production yields nothing"),
        "endpoint_url": config["endpoint_url"],
    }
    try:
        import psycopg
        import psycopg.rows
        from canary_harness import assert_test_database

        from pipe import activation, adapters, db, execution, projects, routed_call
        from pipe.adapters import transport as transport_mod
        from pipe.adapters.base import PreparedRequest, Request
        from pipe.adapters.gemini import GeminiAdapter

        with psycopg.connect(config["dsn"], row_factory=psycopg.rows.dict_row,
                             autocommit=True) as conn:
            db.configure(conn)
            assert_test_database(conn, config["nonce"])
            project = projects.require_project(conn, config["project"])
            attempt = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (config["attempt_id"],))

            # The one substitution: production answers first, and only where it yields nothing
            # does the canary supply the activation object a live transport needs to exist. It
            # does not change the pin, the router's eligibility rule or the data-class decision,
            # and it never touches the committed allowlist.
            production_resolver = routed_call.authorization_for
            routed_call.authorization_for = substituted_resolver(
                production_resolver, config["provider_id"], config["activated_on"])

            # The second substitution, added in step 10, and the same shape as the first: the
            # transport re-proves its activation at the moment it dials, so a canary that supplied
            # an activation only to the resolver would be refused by the transport's own check.
            production_still_active = activation.still_active

            def canary_still_active(held: Any, root: Any = None) -> Any:
                try:
                    return production_still_active(held, root)
                except activation.ActivationRefused:
                    if getattr(held, "provider", None) != config["provider_id"]:
                        raise
                    return held

            activation.still_active = canary_still_active

            built: list[Any] = []

            class CanaryAdapter(GeminiAdapter):
                """The production wire shape and parser, pointed at the canary endpoint."""

                def __init__(self, base_url: str) -> None:
                    super().__init__()
                    self.base_url = base_url
                    # the destination the transport is bound to, and no credential: the echo
                    # server asks for none, and the canary provider holds no real key
                    self.endpoint = base_url
                    self.credential_env = ""
                    self.prepared_url = ""

                def prepare(self, request: Request) -> PreparedRequest:
                    prepared = super().prepare(request)
                    self.prepared_url = self.base_url
                    return PreparedRequest(self.base_url, prepared.headers, prepared.body)

            # The execution path treats a pin whose provider this build has no adapter for as the
            # stub path, which is the rule that keeps a stub from ever dialling. The canary provider
            # is one this build does not ship, so for this one process the canary adds the key: the
            # rule stays "this build has an adapter for the pin", and the canary is the build.
            adapters.IMPLEMENTED = {**adapters.IMPLEMENTED, config["provider_id"]: GeminiAdapter}

            production_build = adapters.build

            def build_adapter(key: str, *, activation: Any = None) -> Any:
                # Production answers first: where the build implements this provider, production
                # builds it and the canary only substitutes the endpoint. Where the build has no
                # adapter for the key (the canary's own provider), the canary supplies one, and it
                # still does not construct a transport: the execution path does that, with the
                # reservation it took.
                try:
                    made = production_build(key, activation=activation)
                    provider_key = made.provider_key
                except adapters.AdapterError:
                    provider_key = key
                adapter = CanaryAdapter(config["endpoint_url"])
                adapter.provider_key = provider_key
                built.append(adapter)
                return adapter

            adapters.build = build_adapter

            prompt_text = ("ROLE\nYou are a stage author for the canary.\n"
                           "INPUTS\n{\"prd\": \"a synthetic requirements document for the canary\"}\n")
            # what the worker itself builds, so the canary asserts on the worker's account rather
            # than on the test process, which never constructs this transport
            constructions_before = len(transport_mod.CONSTRUCTIONS)
            try:
                outcome = execution.run(
                    conn, attempt=attempt, stage_key=config["stage_key"], role="author",
                    project=project, prompt_text=prompt_text, max_output_tokens=64)
                response = outcome["response"]
                result.update({
                    "ok": True,
                    "decision": outcome["decision"]["decision"],
                    "decision_reason": outcome["decision"]["reason"],
                    "prepared_url": built[-1].prepared_url if built else None,
                    "response_text": response.text,
                    "parsed": response.parsed,
                    "usage": response.usage.status,
                    "provider_request_id": response.provider_request_id,
                })
            except routed_call.CallFailed as failed:
                answer = failed.outcome["answer"]
                result.update({
                    "ok": False,
                    "error": str(failed),
                    "error_class": answer.error_class,
                    "attempt_status": answer.attempt_status,
                    "stage_state": answer.stage_state,
                    "prepared_url": built[-1].prepared_url if built else None,
                })
            except Exception as exc:
                result.update({"ok": False, "unexpected": True,
                               "error": f"{type(exc).__name__}: {exc}",
                               "prepared_url": built[-1].prepared_url if built else None})
    except Exception as exc:
        result.update({"ok": False, "refused": True, "error": f"{type(exc).__name__}: {exc}"})
    if constructions_before is not None:
        from pipe.adapters import transport as transport_mod
        result["constructions"] = [list(pair) for pair in
                                   transport_mod.CONSTRUCTIONS[constructions_before:]]
    result_path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return 0


def main(argv: list[str]) -> int:
    if not argv:
        print("usage: canary_worker.py serve <port> <record> <ready> <payload> | dial <config>",
              file=sys.stderr)
        return 2
    if argv[0] == "serve":
        return serve(int(argv[1]), Path(argv[2]), Path(argv[3]), argv[4])
    if argv[0] == "dial":
        return dial(Path(argv[1]))
    print(f"unknown mode {argv[0]!r}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

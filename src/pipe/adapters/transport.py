"""Transports: where an adapter's bytes actually go.

There are two, and the difference is the point. ``FixtureTransport`` replays recorded
responses and is the only transport the test suite uses. ``LiveTransport`` opens a real
HTTP call, and it needs two things that a caller cannot make for itself: an activation proved
against the committed allowlist, and a quota reservation minted by ``pipe.quota.reserve``.

Both are checked before the object exists, so a dormant provider has nothing to dial with, and
neither can a provider that has not reserved capacity. Activation alone is not enough, because
permission to use a provider does not establish that the caller has reserved any of its quota.

The activation is proved a second time at ``post``: a transport constructed while a provider was
activated, and used after the entry was removed or replaced, refuses instead of dialling on a
permission that has since been withdrawn. ``close`` is the end of a transport's life, and a
closed transport does not dial again, so one reservation cannot fund a second call.
"""
from __future__ import annotations

import json
import os
import socket
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from .. import activation as activation_mod
from .. import egress, secrets
from .base import DormantAdapter, PreparedRequest, RedirectRefused, TransportError, WireAnswer

# Every provider key a live transport was constructed for, in this process. The suite asserts over
# this at the end of the session, so a future test that dials a provider shows up as a construction
# that happened rather than as a configuration nobody read.
CONSTRUCTIONS: list[tuple[str, bool]] = []


@dataclass
class FixtureTransport:
    """Replay one recorded answer per URL prefix. No sockets, no keys, no network."""

    responses: dict[str, tuple[int, str]] = field(default_factory=dict)
    headers: dict[str, dict[str, str]] = field(default_factory=dict)
    calls: list[PreparedRequest] = field(default_factory=list)

    def post(self, prepared: PreparedRequest) -> WireAnswer:
        self.calls.append(prepared)
        for prefix, answer in self.responses.items():
            if prepared.url.startswith(prefix):
                status, raw = answer
                return WireAnswer(status, raw, dict(self.headers.get(prefix, {})))
        raise TransportError(f"no recorded response for {prepared.url}")

    def close(self) -> None:
        """A fixture transport holds nothing, and closing it is a no-op."""


def phase_of(reason: object) -> str:
    """What a connection failure actually proves, and no more.

    A refused connection and a name that does not resolve prove nothing was sent: no connection
    existed to send it on, so a retry cannot spend a second time. A timeout proves only that no
    answer came back in time; the provider may have read the request, so it is not retried. Every
    other socket error is unknown, and unknown stays ambiguous rather than being called safe.
    """
    if isinstance(reason, TimeoutError):
        return "read"
    if isinstance(reason, (ConnectionRefusedError, socket.gaierror)):
        return "connect"
    return "unknown"


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """A redirect is a second destination, and this transport is bound to one.

    The binding checks the URL the request was built for. Without this, a 301 or a 307 would carry
    the same bytes to a host nobody named, so the answer is to refuse the redirect rather than to
    follow it and check again.

    The refusal is a RedirectRefused, a TransportError carrying phase "read": a 302 is an answer,
    so the bytes left the process and the first host may have read them. It is classified and held
    for reconciliation, never retried and never followed.
    """

    def redirect_request(self, req: urllib.request.Request, fp: Any, code: int, msg: str,
                         headers: Any, newurl: str) -> Any:
        raise RedirectRefused(
            f"the call to {req.full_url} was answered with a redirect to {newurl}; this transport "
            "is bound to one destination and does not follow it")


def _send(prepared: PreparedRequest, timeout_seconds: float) -> WireAnswer:
    """The one place in this build where bytes leave the process for a provider.

    It is a module function rather than a parameter so that no production signature carries a way
    to replace what dials. The test suite patches this name; nothing in ``src/`` does.

    Redirects are refused rather than followed, because a redirect is a second destination and the
    binding is on the request's origin. One narrowing, stated rather than implied: the binding
    compares the origin of the request URL, not the socket's destination, so a proxy configured in
    the environment still sits between this process and the provider, and this check says nothing
    about where the proxy sends it.
    """
    request = urllib.request.Request(
        prepared.url, data=prepared.body, headers=prepared.headers, method="POST")
    opener = urllib.request.build_opener(_NoRedirects)
    try:
        with opener.open(request, timeout=timeout_seconds) as answer:
            return WireAnswer(answer.status, answer.read().decode("utf-8"),
                              dict(answer.headers.items()))
    except urllib.error.HTTPError as error:
        return WireAnswer(error.code, error.read().decode("utf-8", "replace"),
                          dict(error.headers.items()) if error.headers else {})
    except TimeoutError as error:
        # no answer arrived in time; the provider may have read the request, so this is not a retry
        raise TransportError(
            f"the call to {prepared.url} got no answer in time: {error}", phase="read") from error
    except urllib.error.URLError as error:
        # urllib wraps every OSError raised while sending into URLError, so the reason is what says
        # whether anything could have been sent; the label claims only what it proves
        raise TransportError(f"the call did not reach {prepared.url}: {error.reason}",
                             phase=phase_of(error.reason)) from error


def _origin(url: str) -> tuple[str, str]:
    parts = urlsplit(url)
    return (parts.scheme, parts.netloc)


@dataclass
class LiveTransport:
    """A real HTTP call: constructible only with an activation and a quota reservation.

    The activation is the object ``pipe.activation`` returns after it has proved the committed
    allowlist entry and the owner's record. The reservation is the object ``pipe.quota.reserve``
    returns after it has held the estimate in every window. Passing anything else, or nothing,
    raises: this class is not a place where a provider can quietly dial.
    """

    activation: Any = None
    reservation: Any = None
    endpoint: str | None = None
    credential_env: str | None = None
    # What this call is allowed to carry. Only confidential material is restricted by the egress
    # allowlist; every call is restricted by the single destination above.
    data_class: str = ""
    timeout_seconds: float = 30.0
    _closed: bool = field(default=False, init=False, repr=False)

    # A live call is opt-in by construction, not by configuration. A process that has not asked
    # for one cannot build this object, so no code path reaches a provider by accident: not a
    # test that runs a stage, not a retry, not a caller that hands over a ready transport. The
    # refusal happens here, before a request is built, so an accidental call cannot spend quota
    # or send content to a provider.
    LIVE_OPT_IN_ENV = "PIPE_ALLOW_LIVE_PROVIDER"

    def __post_init__(self) -> None:
        if os.environ.get(self.LIVE_OPT_IN_ENV) != "1":
            raise DormantAdapter(
                "a live transport is refused: this process did not set "
                f"{self.LIVE_OPT_IN_ENV}=1. A provider call is opt-in by construction, because an "
                "accidental live call would spend the owner's quota and send content to a "
                "provider, and no test or default run may do either")
        if self.activation is None or not getattr(self.activation, "commit", None):
            raise DormantAdapter(
                "a live transport needs an activation proved against the committed allowlist; "
                "none was given, so this provider stays dormant")
        self.provider_key = getattr(self.activation, "provider", "")
        if self.reservation is None:
            raise DormantAdapter(
                f"a live transport for {self.provider_key!r} needs a quota reservation; without "
                "one the call would spend capacity nobody held")
        reserved_for = getattr(self.reservation, "provider_id", None)
        if reserved_for != self.provider_key:
            raise DormantAdapter(
                f"the reservation is for {reserved_for!r} and this transport dials "
                f"{self.provider_key!r}; a reservation does not authorise another provider")
        if self.credential_env and secrets.credential(self.credential_env) is None:
            raise DormantAdapter(
                f"{self.provider_key!r} needs {self.credential_env} and this process has no such "
                "credential; a transport for a provider it cannot authenticate to does not exist")
        # "bound" means a destination was named. The credential is the separate wall below: a
        # provider that authenticates needs its variable present, and a substituted provider that
        # dials an echo server holds none, which is why the two are not one condition.
        if not str(self.provider_key).startswith("local-") and not self.endpoint:
            raise DormantAdapter(
                f"{self.provider_key!r} is a network provider and this transport names no "
                "endpoint, so it has no destination it is allowed to dial")
        CONSTRUCTIONS.append((str(self.provider_key), bool(self.endpoint)))

    def post(self, prepared: PreparedRequest) -> WireAnswer:
        # Bound to the destination, not only to a provider name: the URL is the thing that
        # actually reaches a host and spends a quota, so a request for another origin is refused
        # here even though the activation and the reservation were both valid.
        if self.endpoint:
            wanted = _origin(self.endpoint)
            got = _origin(str(getattr(prepared, "url", "")))
            if got != wanted:
                raise DormantAdapter(
                    f"this transport is bound to {self.endpoint!r} and the request is for "
                    f"{getattr(prepared, 'url', '')!r}; a transport does not dial another "
                    "destination")
        # A port in the URL did not come from our code: every adapter endpoint names none. Refusing
        # it here rather than stripping it keeps the destination we check the same string we dial,
        # and the refusal names the port so the record says what was attempted.
        destination = egress.host_of_url(str(getattr(prepared, "url", "")))
        named_port = egress.port_in_url(str(getattr(prepared, "url", "")))
        if named_port is not None and not egress.is_loopback(destination):
            raise egress.EgressRefused(
                destination,
                f"the request URL names port {named_port} explicitly, and no endpoint this pipeline "
                "builds carries a port: a destination with one did not come from our code, so it is "
                "refused rather than normalised into the host we expected")
        if self.data_class == "confidential":
            # The confidential allowlist is checked here, before a socket exists, so a refusal is a
            # refusal and not a connection that failed. The refusal names the host and the reason and
            # is classified like any other, which is what puts it in the record.
            egress.check(destination, data_class=self.data_class)
        if self._closed:
            raise DormantAdapter(
                f"this {self.provider_key!r} transport was settled and closed; one reservation "
                "does not fund a second call")
        try:
            activation_mod.still_active(self.activation)
        except activation_mod.ActivationRefused as refusal:
            raise DormantAdapter(
                f"{self.provider_key!r} is no longer activated, so this transport will not dial: "
                f"{refusal}") from None
        return _send(prepared, self.timeout_seconds)

    def close(self) -> None:
        self._closed = True


def fixture_answers(path: str) -> dict[str, tuple[int, str]]:
    """Load a recorded pair file: ``{"answers": {"<url prefix>": {"status": 200, "body": ...}}}``."""
    with open(path, encoding="utf-8") as handle:
        data = json.loads(handle.read())
    answers: dict[str, tuple[int, str]] = {}
    for prefix, answer in data["answers"].items():
        body = answer["body"]
        text = body if isinstance(body, str) else json.dumps(body)
        answers[prefix] = (int(answer["status"]), text)
    return answers

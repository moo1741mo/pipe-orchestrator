"""The pinned rendering toolchain, read from its lock file rather than remembered.

The four rendered gates (G2-01 axe, G2-04 overflow, G2-05 keyboard, G2-06 touch targets) need a real
engine, and the definition's condition is that a later image change must not be able to change the engine
behind a certified result without changing the evidence. So the evidence names the versions of node,
playwright, chromium, axe-core and html-validate together with the hash of the lock file that fixed them,
and every one of those facts is read here from the installed tree rather than typed into a document.

The toolchain does not travel as plan bytes: it is several hundred megabytes of browser. It is mounted
read-only into the sandbox by `gate_sandbox.run`, and the plan records the mount and the pin, so a changed
toolchain changes the plan's identity rather than quietly changing what a gate ran on.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

from . import paths

DIRECTORY = 'var/toolchain'
TARGET = '/toolchain'
LOCK = 'package-lock.json'
NODE = '/usr/bin/node'
PACKAGES = ('playwright', 'axe-core', 'html-validate')


class ToolchainUnavailable(RuntimeError):
    """The pinned toolchain is not installed here, so no rendered gate can claim a version."""


def root() -> Path:
    return paths.ROOT / DIRECTORY


def lock_path() -> Path:
    return root() / LOCK


def pin() -> str:
    """SHA-256 of the lock file that fixes every package version."""
    path = lock_path()
    if not path.is_file():
        raise ToolchainUnavailable(f'{DIRECTORY}/{LOCK} is missing, so the toolchain has no pin to name')
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _locked_versions() -> dict[str, str]:
    path = lock_path()
    if not path.is_file():
        raise ToolchainUnavailable(f'{DIRECTORY}/{LOCK} is missing, so the toolchain has no pin to name')
    packages = json.loads(path.read_text()).get('packages', {})
    found: dict[str, str] = {}
    for name in PACKAGES:
        entry = packages.get(f'node_modules/{name}')
        if not entry or 'version' not in entry:
            raise ToolchainUnavailable(f'{name} is not pinned in {DIRECTORY}/{LOCK}')
        found[name] = str(entry['version'])
    return found


def _chromium() -> tuple[str, str]:
    path = root() / 'node_modules' / 'playwright-core' / 'browsers.json'
    if not path.is_file():
        raise ToolchainUnavailable('playwright-core/browsers.json is missing, so the browser build is unknown')
    for entry in json.loads(path.read_text()).get('browsers', []):
        if entry.get('name') == 'chromium':
            return str(entry.get('browserVersion')), str(entry.get('revision'))
    raise ToolchainUnavailable('playwright-core/browsers.json names no chromium build')


def node_version() -> str:
    if not Path(NODE).is_file():
        raise ToolchainUnavailable(f'{NODE} is missing, so the interpreter the gate runs on is unknown')
    out = subprocess.run([NODE, '--version'], capture_output=True, text=True, timeout=30)
    if out.returncode != 0 or not out.stdout.strip():
        raise ToolchainUnavailable(f'{NODE} --version failed: {out.stderr.strip()[:200]}')
    return out.stdout.strip().lstrip('v')


def describe() -> str:
    """One line naming every version the evidence needs, plus the lock's hash.

    It begins with ``node <version>`` so it is a live tool version by the same test every other gate's
    tool string passes; the rest of the line is what a reader needs to reproduce the engine.
    """
    versions = _locked_versions()
    chromium, revision = _chromium()
    return (f'node {node_version()}; playwright {versions["playwright"]}; '
            f'chromium {chromium} (playwright build {revision}); axe-core {versions["axe-core"]}; '
            f'html-validate {versions["html-validate"]}; lock sha256 {pin()}')


def env() -> tuple[tuple[str, str], ...]:
    """The variables a rendered gate needs, named here because the sandbox clears the environment.

    `gate_sandbox.run` passes an empty environment, so nothing the host happens to export can reach a gate.
    That is the right default and it means the toolchain's own variables have to be declared: where the
    modules live, and where playwright's browser builds were installed (`PLAYWRIGHT_BROWSERS_PATH=0` put them
    inside the package tree rather than in a home directory, which the sandbox does not have).
    """
    return (('TC_MODULES', f'{TARGET}/node_modules/'),
            ('PLAYWRIGHT_BROWSERS_PATH', f'{TARGET}/node_modules/playwright-core/.local-browsers'))


def mounts() -> tuple[tuple[str, str], ...]:
    """The read-only bind the rendered gates need: (host source, in-sandbox target)."""
    if not root().is_dir():
        raise ToolchainUnavailable(f'{DIRECTORY} is not installed in this tree')
    return ((str(root().resolve()), TARGET),)

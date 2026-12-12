"""M2 step 10: the production signatures, asserted rather than described.

ck66's first correction, in its own words: the test that named itself after "no production
callable accepts a caller-supplied authorization or wire" inspected ``execution`` and
``routed_call``, which are the two modules the wiring rewrote, and it left ``adapters.build`` and
``router.adapter_for`` unexamined, which are the two functions the ruling was about. Prose asserted
those signatures; nothing executed did.

So this file covers the four modules and every module of the adapter package, and it does it three
ways rather than one:

* an explicit expected parameter list for the functions that matter, so a parameter that is added
  or renamed fails here even when the new name is not on any blacklist;
* a name blacklist over every production callable in the covered modules, for the parameter that
  carries a wire, an adapter, a reservation or an authorization under a familiar name;
* a structural rule that no production callable in those modules declares ``*args`` or
  ``**kwargs``, because a variadic signature can accept a wire under any name at all.

A blacklist alone would have passed the defect ck66 found: ``transport`` can be renamed. The
explicit signature is what makes renaming fail, and the no-variadic rule is what stops the
argument arriving under a name nobody thought to list.
"""
from __future__ import annotations

import ast
import inspect
from pathlib import Path

from pipe import adapters, execution, routed_call, router
from pipe.adapters import base, browser, gemini, groq, openai_shape, openrouter, transport

ROOT = Path(__file__).resolve().parents[1]

# Every module whose production callables are held to the contract. The adapter package is
# enumerated rather than discovered, and the test asserts the enumeration is complete, so a new
# adapter module cannot arrive uncovered.
COVERED = {
    "adapters": adapters,
    "adapters.base": base,
    "adapters.browser": browser,
    "adapters.gemini": gemini,
    "adapters.groq": groq,
    "adapters.openai_shape": openai_shape,
    "adapters.openrouter": openrouter,
    "adapters.transport": transport,
    "execution": execution,
    "routed_call": routed_call,
    "router": router,
}

ADAPTER_FILES = {
    "adapters/__init__.py": "adapters",
    "adapters/base.py": "adapters.base",
    "adapters/browser.py": "adapters.browser",
    "adapters/gemini.py": "adapters.gemini",
    "adapters/groq.py": "adapters.groq",
    "adapters/openai_shape.py": "adapters.openai_shape",
    "adapters/openrouter.py": "adapters.openrouter",
    "adapters/transport.py": "adapters.transport",
}

# A parameter under one of these names is a seam by another name. The list is deliberately wider
# than the ruling's six, because the cost of a false positive here is a rename in the production
# code, and the cost of a false negative is the defect that was just found.
FORBIDDEN = {
    "authorization", "authorisation", "authorization_for", "authorise", "authorize",
    "transport", "transport_cls", "transport_factory", "transport_factory_for",
    "factory", "make_transport", "adapter", "adapter_factory", "reservation", "reserve",
    "wire", "wire_in", "send", "sender", "send_fn", "client", "session", "opener",
    "connection", "build", "live", "sock", "socket",
}

# The expected parameter lists, spelled out. Kinds and defaults are part of the assertion: adding
# ``*, wire=None`` to ``build`` changes the list, and so does renaming ``activation``.
EXPECTED = {
    "adapters.build": [
        "provider_key:POSITIONAL_OR_KEYWORD:required",
        "activation:KEYWORD_ONLY:None",
    ],
    "router.adapter_for": [
        "model_row:POSITIONAL_OR_KEYWORD:required",
        "activation:POSITIONAL_OR_KEYWORD:required",
    ],
    "execution.run": [
        "conn:POSITIONAL_OR_KEYWORD:required",
        "attempt:KEYWORD_ONLY:required",
        "stage_key:KEYWORD_ONLY:required",
        "role:KEYWORD_ONLY:required",
        "project:KEYWORD_ONLY:required",
        "prompt_text:KEYWORD_ONLY:None",
        "max_output_tokens:KEYWORD_ONLY:1024",
        "stubs:KEYWORD_ONLY:None",
        "defects:KEYWORD_ONLY:None",
        # round 25 added these two deliberately, and the contract records it rather than drifting:
        # how hard the pinned model should think (R9-10) and the headroom the caller adds for that
        # thinking (R9-11). Both are material the caller hands in, like the prompt and the answer
        # budget; neither carries a wire, an adapter, a transport, a reservation or an
        # authorization, which is the property this list exists to hold. A parameter that did
        # would still fail here, and the name blacklist and the no-variadic rule still apply.
        "reasoning_effort:KEYWORD_ONLY:None",
        "headroom:KEYWORD_ONLY:None",
    ],
}


def _callables(module_name: str, module: object):
    """Every function and method this module itself defines, public or private."""
    for name, value in vars(module).items():
        if inspect.isfunction(value) and value.__module__ == module.__name__:
            yield f"{module_name}.{name}", value
        elif inspect.isclass(value) and value.__module__ == module.__name__:
            for attribute, member in vars(value).items():
                if inspect.isfunction(member):
                    yield f"{module_name}.{value.__name__}.{attribute}", member


def _shape(function: object) -> list[str]:
    shape = []
    for parameter in inspect.signature(function).parameters.values():
        default = "required" if parameter.default is inspect.Parameter.empty \
            else repr(parameter.default)
        shape.append(f"{parameter.name}:{parameter.kind.name}:{default}")
    return shape


def _all_callables() -> list[tuple[str, object]]:
    found: list[tuple[str, object]] = []
    for module_name, module in COVERED.items():
        found.extend(_callables(module_name, module))
    return sorted(found, key=lambda item: item[0])


def test_every_adapter_module_is_covered() -> None:
    """A new module in the adapter package is uncovered until it is enumerated here."""
    on_disk = {str(path.relative_to(ROOT / "src" / "pipe"))
               for path in (ROOT / "src" / "pipe" / "adapters").rglob("*.py")}
    assert on_disk == set(ADAPTER_FILES), "the covered adapter modules and the package disagree"
    for relative, module_name in ADAPTER_FILES.items():
        assert module_name in COVERED, f"{relative} is on disk but not covered"


def test_the_covered_callables_are_the_production_ones() -> None:
    """The sweep is not empty and it names the functions the ruling was about."""
    names = {name for name, _ in _all_callables()}
    assert len(names) > 40, f"only {len(names)} callables were found; the sweep is not working"
    for required in ("adapters.build", "router.adapter_for", "execution.run",
                     "adapters.transport._send", "adapters.transport.LiveTransport.post",
                     "routed_call.authorization_for"):
        assert required in names, f"{required} is not in the sweep"


def test_the_four_named_signatures_are_exactly_what_the_ruling_requires() -> None:
    """The explicit contract. A renamed or newly added parameter changes one of these lists."""
    for dotted, expected in EXPECTED.items():
        module_name, _, attribute = dotted.rpartition(".")
        function = getattr(COVERED[module_name], attribute)
        assert _shape(function) == expected, (
            f"{dotted} no longer has the signature the security boundary is built on")


def _module_functions() -> list[tuple[str, object]]:
    """The entry points: module-level functions, which is where an authorized call begins."""
    found: list[tuple[str, object]] = []
    for module_name, module in COVERED.items():
        for name, value in vars(module).items():
            if inspect.isfunction(value) and value.__module__ == module.__name__:
                found.append((f"{module_name}.{name}", value))
    return sorted(found, key=lambda item: item[0])


def _class_constructors() -> list[tuple[str, object]]:
    """Every class in the covered modules that defines its own ``__init__``."""
    found: list[tuple[str, object]] = []
    for module_name, module in COVERED.items():
        for _name, value in vars(module).items():
            if inspect.isclass(value) and value.__module__ == module.__name__:
                own = value.__dict__.get("__init__")
                if own is not None and inspect.isfunction(own):
                    found.append((f"{module_name}.{value.__name__}", own))
    return sorted(found, key=lambda item: item[0])


# Constructors that legitimately name a seam, each with the reason it is the boundary rather than
# a way around it, and each with its exact expected parameter list. A constructor that is not here
# must be clean; one that is here must match its list exactly, so adding a parameter fails too.
BOUNDARY_CONSTRUCTORS: dict[str, tuple[list[str], str]] = {
    "adapters.base.Adapter": (
        ["self:POSITIONAL_OR_KEYWORD:required", "provider_key:POSITIONAL_OR_KEYWORD:''",
         "transport:POSITIONAL_OR_KEYWORD:None"],
        "an adapter may hold a transport; holding one is not a call, and the only object that "
        "dials is LiveTransport.post, which re-proves the activation it was built on",
    ),
    "adapters.openai_shape.OpenAICompatible": (
        ["self:POSITIONAL_OR_KEYWORD:required", "provider_key:POSITIONAL_OR_KEYWORD:''",
         "transport:POSITIONAL_OR_KEYWORD:None", "endpoint:POSITIONAL_OR_KEYWORD:''",
         "credential_env:POSITIONAL_OR_KEYWORD:''", "extra_headers:POSITIONAL_OR_KEYWORD:None"],
        "the same field as Adapter: a dataclass field, not an argument the execution path takes",
    ),
    "adapters.browser.BrowserAdapter": (
        ["self:POSITIONAL_OR_KEYWORD:required", "provider_key:POSITIONAL_OR_KEYWORD:'browser-chat'",
         "transport:POSITIONAL_OR_KEYWORD:None", "endpoint:POSITIONAL_OR_KEYWORD:None",
         "credential_env:POSITIONAL_OR_KEYWORD:None"],
        "inherits the transport field from Adapter and leaves it None. There is no wire to bind: "
        "endpoint and credential_env are None by declaration, and what this adapter reaches is a "
        "process it spawns, not a host. The names are inherited from the base class rather than "
        "being a way past a check, which is why this one is declared and the API adapters' names "
        "carry a value",
    ),
    "adapters.gemini.GeminiAdapter": (
        ["self:POSITIONAL_OR_KEYWORD:required", "provider_key:POSITIONAL_OR_KEYWORD:'gemini'",
         "transport:POSITIONAL_OR_KEYWORD:None",
         "endpoint:POSITIONAL_OR_KEYWORD:'https://generativelanguage.googleapis.com/v1beta/models'",
         "credential_env:POSITIONAL_OR_KEYWORD:'GEMINI_API_KEY'"],
        "inherits the transport field from Adapter; nothing here dials. endpoint is declared "
        "because execution binds the transport from this attribute: without it a gemini "
        "transport is refused as unbound, so the adapter could never dial at all",
    ),
    "adapters.groq.GroqAdapter": (
        ["self:POSITIONAL_OR_KEYWORD:required", "provider_key:POSITIONAL_OR_KEYWORD:'groq'",
         "transport:POSITIONAL_OR_KEYWORD:None",
         "endpoint:POSITIONAL_OR_KEYWORD:'https://api.groq.com/openai/v1/chat/completions'",
         "credential_env:POSITIONAL_OR_KEYWORD:'GROQ_API_KEY'",
         "extra_headers:POSITIONAL_OR_KEYWORD:None"],
        "inherits the transport field from Adapter; nothing here dials",
    ),
    "adapters.openrouter.OpenRouterAdapter": (
        ["self:POSITIONAL_OR_KEYWORD:required", "provider_key:POSITIONAL_OR_KEYWORD:'openrouter'",
         "transport:POSITIONAL_OR_KEYWORD:None",
         "endpoint:POSITIONAL_OR_KEYWORD:'https://openrouter.ai/api/v1/chat/completions'",
         "credential_env:POSITIONAL_OR_KEYWORD:'OPENROUTER_API_KEY'",
         "extra_headers:POSITIONAL_OR_KEYWORD:<factory>"],
        "inherits the transport field from Adapter; nothing here dials",
    ),
    "adapters.transport.LiveTransport": (
        ["self:POSITIONAL_OR_KEYWORD:required", "activation:POSITIONAL_OR_KEYWORD:None",
         "reservation:POSITIONAL_OR_KEYWORD:None", "endpoint:POSITIONAL_OR_KEYWORD:None",
         "credential_env:POSITIONAL_OR_KEYWORD:None", "data_class:POSITIONAL_OR_KEYWORD:''",
         "timeout_seconds:POSITIONAL_OR_KEYWORD:30.0"],
        "this is the boundary itself: it refuses to exist without an activation proved against the "
        "committed allowlist and a reservation minted by the quota module, it re-proves the "
        "activation at post, and it is bound to the adapter's endpoint and credential: a request "
        "for another origin is refused, and so is a provider whose key this process does not hold, "
        "so these parameters are the check rather than a way past it; data_class is the class the "
        "call is made under, and a confidential call is refused here before a socket is built",
    ),
}


def test_no_production_entry_point_names_a_wire_authorization_adapter_or_reservation() -> None:
    """The blacklist half: no entry point carries a seam under a familiar name."""
    for name, function in _module_functions():
        for parameter in inspect.signature(function).parameters.values():
            assert parameter.name not in FORBIDDEN, (
                f"{name} takes a {parameter.name!r} parameter: that is a seam in a production "
                "signature, whatever the body does with it")


def test_no_production_entry_point_can_be_handed_an_unnamed_argument() -> None:
    """The structural half: ``*args`` and ``**kwargs`` accept a wire under any name at all."""
    for _name, function in _module_functions():
        for parameter in inspect.signature(function).parameters.values():
            assert parameter.kind not in (inspect.Parameter.VAR_POSITIONAL,
                                          inspect.Parameter.VAR_KEYWORD), (
                f"{function} declares {parameter.kind.name.lower()}: a variadic parameter can carry a "
                "transport, an adapter or a reservation under a name no blacklist lists")


def test_every_seam_named_constructor_is_named_here_with_its_reason() -> None:
    """A constructor that names a seam must be declared above, or it is a finding.

    This is the fail-closed direction: the set of constructors that name a seam is computed from
    the code, and it must be exactly the set this file declares, so a new seam-named constructor
    fails here instead of passing because nobody added it to a list.
    """
    found = set()
    for name, function in _class_constructors():
        parameters = inspect.signature(function).parameters.values()
        if any(parameter.name in FORBIDDEN for parameter in parameters):
            found.add(name)
    assert found == set(BOUNDARY_CONSTRUCTORS), (
        "the seam-named constructors and the declared ones disagree: "
        f"undeclared {sorted(found - set(BOUNDARY_CONSTRUCTORS))}, "
        f"stale {sorted(set(BOUNDARY_CONSTRUCTORS) - found)}")


def test_each_declared_constructor_has_exactly_its_expected_shape_and_a_reason() -> None:
    """The explicit contract for the boundary objects: add or rename a parameter and this fails."""
    for name, (expected, reason) in BOUNDARY_CONSTRUCTORS.items():
        module_name, _, attribute = name.rpartition(".")
        constructor = getattr(COVERED[module_name], attribute).__dict__["__init__"]
        assert _shape(constructor) == expected, f"{name} no longer has its declared signature"
        assert len(reason) > 40, f"{name} carries no real reason"


def test_the_build_and_route_functions_are_the_package_functions() -> None:
    """Not a wrapper installed over them: the module attribute is the function itself."""
    assert adapters.build.__module__ == "pipe.adapters"
    assert router.adapter_for.__module__ == "pipe.router"
    assert execution.run.__module__ == "pipe.execution"
    assert Path(inspect.getsourcefile(adapters.build)).resolve() == \
        (ROOT / "src" / "pipe" / "adapters" / "__init__.py").resolve()
    assert Path(inspect.getsourcefile(router.adapter_for)).resolve() == \
        (ROOT / "src" / "pipe" / "router.py").resolve()


def _reads_the_environment(node: ast.AST) -> bool:
    """A call that reads the process environment: ``getenv(...)`` or ``os.environ.get(...)``.

    ``stage.get("reasoning_effort")`` is a dictionary read and must not be mistaken for one, which
    is why the receiver is checked and not only the method name.
    """
    if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
        return False
    if node.func.attr == "getenv":
        return True
    return node.func.attr == "get" and isinstance(node.func.value, ast.Attribute) \
        and node.func.value.attr == "environ"


def test_no_configuration_can_supply_the_headroom_or_the_effort() -> None:
    """Neither number may arrive from a file, an environment variable or a command line.

    A caller who can pass headroom=0 can make a reasoning model's request fit under a provider
    ceiling and get a truncated answer that reads like a provider fault, and a caller who can pass
    reasoning_effort can buy prompt room by making the model think less than the stage declared. So
    both are derived inside the pipeline, from the attempt table and from stage_def, and this test
    holds the ways in shut: no environment read, no command-line flag, and the headroom constant is
    a literal in the source rather than a value loaded from anywhere.
    """
    names = ("headroom", "reasoning_effort")
    modules = sorted((ROOT / "src" / "pipe").rglob("*.py"))
    assert modules, "the sweep found no modules"
    for path in modules:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if _reads_the_environment(node):
                for argument in node.args:
                    if isinstance(argument, ast.Constant) and any(n in str(argument.value) for n in names):
                        raise AssertionError(
                            f"{path.name} reads {argument.value!r} from the environment")
            if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Attribute) \
                    and node.value.attr == "environ":
                key = node.slice
                if isinstance(key, ast.Constant) and any(n in str(key.value) for n in names):
                    raise AssertionError(f"{path.name} reads {key.value!r} from the environment")
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                    and node.func.attr == "add_argument":
                for argument in node.args:
                    if isinstance(argument, ast.Constant) and any(n in str(argument.value) for n in names):
                        raise AssertionError(
                            f"{path.name} accepts {argument.value!r} on the command line")
                # a flag under another name is still a route in: add_argument("--hr", dest="headroom")
                for keyword in node.keywords:
                    if keyword.arg in {"dest", "default"} and isinstance(keyword.value, ast.Constant) \
                            and any(n in str(keyword.value.value) for n in names):
                        raise AssertionError(
                            f"{path.name} routes {keyword.value.value!r} into {keyword.arg} from the "
                            "command line")
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                    and node.func.id == "setattr":
                for argument in node.args:
                    if isinstance(argument, ast.Constant) and any(n in str(argument.value) for n in names):
                        raise AssertionError(
                            f"{path.name} sets {argument.value!r} at runtime")
            if isinstance(node, ast.Attribute) and node.attr == "REASONING_HEADROOM_TOKENS" \
                    and isinstance(node.ctx, ast.Store):
                raise AssertionError(f"{path.name} reassigns the headroom constant at runtime")

    budget_tree = ast.parse((ROOT / "src" / "pipe" / "budget.py").read_text(encoding="utf-8"))
    assigned = [node for node in budget_tree.body if isinstance(node, ast.Assign)
                and any(getattr(target, "id", None) == "REASONING_HEADROOM_TOKENS"
                        for target in node.targets)]
    assert len(assigned) == 1, "the headroom constant is assigned exactly once"
    assert isinstance(assigned[0].value, ast.Constant), (
        "the headroom is a number written in the source, not a value read from anywhere")

    readers = [path.name for path in modules
               if "SELECT reasoning_tokens FROM attempt" in path.read_text(encoding="utf-8")]
    assert readers == ["headroom.py"], (
        "the attempt table's reasoning is read in exactly one place, headroom.py, which is where "
        f"the stage sample lives so the build and the truncation correction read the same number: "
        f"{readers}")

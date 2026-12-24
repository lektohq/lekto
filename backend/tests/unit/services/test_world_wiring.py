"""`World` has the services as `build_services` wires them: each compared field by field with
the one of the memory container, but for what `REPLACED` names."""

import ast
import inspect
from collections.abc import Collection, Iterator, Mapping
from dataclasses import fields, replace
from enum import Enum
from pathlib import Path
from types import FunctionType, MethodType
from typing import Any

from lekto.adapters.inbound.services import Services
from lekto.adapters.outbound.memory import FakeOidcProvider, ManualClock
from lekto.composition.container import build_memory_container, build_services
from lekto.core.domain.pipeline import NODES, Node
from tests import builders, service_suite
from tests.source_files import python_files
from tests.unit.services import rules_support, support
from tests.unit.services.support import World

EXECUTORS = "AsideJobs._executors"
"""The executors of the pipeline, met first in its jobs beside processing."""
REPLACED = {
    EXECUTORS: "a node no test names does nothing and passes; `keep` leaves the container's",
}
"""What `World` has otherwise than the container, `Class.field`, and why."""
SERVICES = 44
"""How many services there are to compare, at least."""
WIRED = (builders, rules_support, service_suite, support)
"""The modules that take their services from the container."""
BY_HAND = {
    "search_support.py": "the index and the embeddings, read anew each time",
    "test_accounts.py": "the rules of `UserService`, which count what they are asked",
    "test_bulk.py": "the search",
    "test_classifier.py": "the policy, and a classifier that cannot be measured",
    "test_documents.py": "the length of a piece of text",
    "test_editing.py": "a commit cancelled while it is answered",
    "test_intake_folders.py": "the paths of Lekto's own data",
    "test_jobs.py": "the size of the sample",
    "test_pipeline.py": "the executors, one of which is missing",
    "test_proposals.py": "the documents, changed by another between two steps",
    "test_push.py": "the sender",
    "test_rule_management.py": "the language",
    "test_trash.py": "a trash that keeps nothing",
    "test_updates.py": "the feed of releases and the version that runs",
    "test_vision_by_setting.py": "the pipeline",
}
"""The test files that build a service themselves, each with what it puts in the place of the
container's. This list may only shrink: a test that replaces nothing asks the world."""


def differences(
    ours: object, theirs: object, at: str, seen: set[tuple[int, int]] | None = None
) -> Iterator[str]:
    """The fields (`Class.field`) in which two objects differ, into every object of Lekto they
    hold; an object of a library without an equality of its own counts by its class."""
    seen = set() if seen is None else seen
    if ours is theirs or (id(ours), id(theirs)) in seen:
        return
    seen.add((id(ours), id(theirs)))
    if type(ours) is not type(theirs) or isinstance(ours, Enum | type):
        yield at
    elif isinstance(ours, MethodType) and isinstance(theirs, MethodType):
        yield from differences(ours.__func__, theirs.__func__, at, seen)
        yield from differences(ours.__self__, theirs.__self__, at, seen)
    elif isinstance(ours, FunctionType) and isinstance(theirs, FunctionType):
        if ours.__code__ is not theirs.__code__:
            yield at
            return
        cells = zip(ours.__closure__ or (), theirs.__closure__ or (), strict=True)
        for name, (cell, other) in zip(ours.__code__.co_freevars, cells, strict=True):
            held = f"{ours.__name__}.{name}"
            yield from differences(cell.cell_contents, other.cell_contents, held, seen)
    elif isinstance(ours, Mapping) and isinstance(theirs, Mapping):
        if ours.keys() != theirs.keys():
            yield at
            return
        for key in ours:
            yield from differences(ours[key], theirs[key], at, seen)
    elif isinstance(ours, list | tuple) and isinstance(theirs, list | tuple):
        if len(ours) != len(theirs):
            yield at
            return
        for mine, its in zip(ours, theirs, strict=True):
            yield from differences(mine, its, at, seen)
    elif type(ours).__module__.startswith("lekto."):
        mine, its = held_by(ours), held_by(theirs)
        for name in sorted(mine.keys() | its.keys()):
            held = f"{type(ours).__name__}.{name}"
            if name in mine and name in its:
                yield from differences(mine[name], its[name], held, seen)
            else:
                yield held
    elif type(ours).__eq__ is not object.__eq__ and ours != theirs:
        yield at


def held_by(item: object) -> dict[str, object]:
    """The fields of an object, in its `__dict__` or its slots."""
    slots = [name for kind in type(item).__mro__ for name in getattr(kind, "__slots__", ())]
    held = {name: getattr(item, name) for name in slots if hasattr(item, name)}
    return held | getattr(item, "__dict__", {})


def of_the_container(world: World) -> Services:
    """The services the composition builds from the settings of `world`, with an identity
    provider, which the memory container has none of."""
    container = build_memory_container(ManualClock(world.clock.now()), world.settings)
    return build_services(replace(container, oidc=FakeOidcProvider()), world.settings)


def compared(ours: Services, theirs: Services) -> tuple[int, set[str]]:
    """How many services both have, and the fields in which they differ."""
    count, found = 0, set[str]()
    for name in (field.name for field in fields(Services)):
        mine, its = getattr(ours, name), getattr(theirs, name)
        count += mine is not None and its is not None
        found.update(differences(mine, its, f"Services.{name}"))
    return count, found


def test_every_service_of_the_world_is_the_one_the_composition_builds() -> None:
    """`World` hands on every service of `Services` under its name, and builds none itself."""
    world = World()
    names = [field.name for field in fields(Services)]
    missing = [name for name in names if not hasattr(world, name)]
    assert not missing, f"`World` hands on no {', '.join(missing)}"
    own = []
    for name in names:
        given: Any = getattr(world, name)
        service = given() if inspect.ismethod(given) else given
        if service is not getattr(world.services, name):
            own.append(name)
    assert not own, f"`World` has {', '.join(own)} not from `build_services`"


def test_the_services_of_the_world_have_the_fields_of_the_container_s() -> None:
    world = World()
    count, found = compared(world.services, of_the_container(world))
    assert count >= SERVICES
    unnamed, gone = found - REPLACED.keys(), REPLACED.keys() - found
    assert not unnamed, f"wired otherwise than by `build_services`: {sorted(unnamed)}"
    assert not gone, f"no longer different, take it out of `REPLACED`: {sorted(gone)}"


def test_a_node_that_is_kept_is_the_container_s() -> None:
    world = World()
    kept = world.wired(keep=[node for node in NODES if node is not Node.RECEIVE])
    _, found = compared(kept, of_the_container(world))
    assert found == REPLACED.keys() - {EXECUTORS}


def test_the_desk_of_the_world_is_the_one_of_the_rules() -> None:
    world = World()
    rules: Any = of_the_container(world).pipeline.executor(Node.APPLY_RULES)
    assert list(differences(world.desk(), rules._desk, "desk")) == []


def calls_of(classes: Collection[str], path: Path) -> list[str]:
    """Where the file at `path` calls one of `classes`, each as `file:line class`."""
    return [
        f"{path.name}:{call.lineno} {name}"
        for call in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(call, ast.Call)
        and (name := getattr(call.func, "id", getattr(call.func, "attr", ""))) in classes
    ]


def test_no_service_and_no_node_is_built_beside_the_composition() -> None:
    """No call of the class of a service, a node or the rules on a change in `WIRED`."""
    services = of_the_container(World())
    built = [getattr(services, field.name) for field in fields(Services)]
    built += [services.pipeline.executor(node) for node in NODES if node is not Node.RECEIVE]
    built += [services.documents._rules]
    classes = {type(item).__name__ for item in built}
    assert len(classes) >= SERVICES
    by_hand = [call for module in WIRED for call in calls_of(classes, Path(str(module.__file__)))]
    assert not by_hand, f"built by hand, not by `build_services`: {by_hand}"


def test_a_test_builds_a_service_only_to_replace_something() -> None:
    services = of_the_container(World())
    classes = {type(getattr(services, field.name)).__name__ for field in fields(Services)}
    calls = {
        path.name: found
        for path in python_files(Path(__file__).parent, at_least=80)
        if (found := calls_of(classes, path))
    }
    unnamed = [call for name, found in calls.items() if name not in BY_HAND for call in found]
    assert not unnamed, f"built by hand, not taken from the world: {unnamed}"
    assert not BY_HAND.keys() - calls.keys(), "builds none any more, take it out of `BY_HAND`"

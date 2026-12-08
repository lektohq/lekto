"""The contract "Core is plain Python" (`pyproject.toml`) names the libraries of the backend."""

import re
import tomllib
from importlib.metadata import packages_distributions
from pathlib import Path

PYPROJECT = Path(__file__).parents[2] / "pyproject.toml"

ALLOWED_IN_CORE: dict[str, str] = {}
"""Runtime dependencies (by distribution name) the core may import, each with its reason."""


def normalised(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def test_the_core_contract_names_each_runtime_dependency() -> None:
    project = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    contracts = project["tool"]["importlinter"]["contracts"]
    forbidden = {
        module
        for contract in contracts
        if contract["name"].startswith("Core is plain Python")
        for module in contract["forbidden_modules"]
    }
    modules: dict[str, set[str]] = {}
    for module, distributions in packages_distributions().items():
        for distribution in distributions:
            modules.setdefault(normalised(distribution), set()).add(module)
    missing = []
    for requirement in project["project"]["dependencies"]:
        name = normalised(re.split(r"[\[<>=!~ ]", requirement, maxsplit=1)[0])
        if name not in ALLOWED_IN_CORE and not modules[name] & forbidden:
            missing.append(f"{name} ({', '.join(sorted(modules[name]))})")
    assert not missing, f"not in forbidden_modules of the core contract: {missing}"
    assert all(normalised(name) in modules for name in ALLOWED_IN_CORE)

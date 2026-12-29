"""Loads evaluators written by the people who run this server. See docs/CUSTOM_EVALUATORS.md.

Only classes named in EVALFORGE_EVALUATOR_ALLOWLIST are loaded, and no request can add to that list. They run
inside the worker with all of its rights, so the list is for code you trust.
"""

import importlib
import inspect
import re
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

from evalforge.errors import InfraError
from evalforge.evaluators.base import Evaluator


def _load(target: str, taken: set[str]) -> type[Evaluator]:
    module_name, _, class_name = target.partition(":")
    if not re.fullmatch(r"[\w.]+:\w+", target):
        raise ValueError("write it as package.module:Class")
    try:
        module = importlib.import_module(module_name)
        source = Path(inspect.getfile(module)).read_bytes()
    except Exception as exc:
        raise ValueError(f"{module_name} cannot be loaded: {type(exc).__name__}: {exc}") from exc
    found = getattr(module, class_name, None)
    if found is None:
        raise ValueError(f"{module_name} has no {class_name}")
    if not (isinstance(found, type) and issubclass(found, Evaluator)):
        raise ValueError(f"{class_name} is not an Evaluator")
    name = getattr(found, "name", "")
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,99}", name):
        raise ValueError(f"its name '{name}' must be small letters, digits and _")
    if name.startswith("judge_"):
        raise ValueError(f"its name '{name}' starts with judge_, which is for language model judges")
    if name in taken:
        raise ValueError(f"its name '{name}' is already taken")
    found.source_hash = sha256(source).hexdigest()
    return found


@lru_cache
def load_custom(targets: tuple[str, ...], built_in: frozenset[str]) -> dict[str, type[Evaluator]]:
    """The listed evaluators by name. One that cannot be used stops everything, with a message that names it:
    leaving it out quietly would look like a check that passed."""
    loaded: dict[str, type[Evaluator]] = {}
    for target in targets:
        try:
            evaluator = _load(target, {*built_in, *loaded})
        except ValueError as exc:
            raise InfraError(f"EVALFORGE_EVALUATOR_ALLOWLIST: {target} cannot be used: {exc}") from exc
        loaded[evaluator.name] = evaluator
    return loaded

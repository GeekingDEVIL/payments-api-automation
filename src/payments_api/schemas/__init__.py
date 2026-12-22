import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

_DIR = Path(__file__).parent


@lru_cache
def load(name: str) -> dict[str, Any]:
    return json.loads((_DIR / f"{name}.json").read_text())


def violations(body: Any, name: str) -> list[str]:
    validator = Draft202012Validator(load(name))
    return [
        f"{'/'.join(str(p) for p in e.path) or '<root>'}: {e.message}" for e in validator.iter_errors(body)
    ]


def assert_matches(body: Any, name: str) -> None:
    found = violations(body, name)
    assert not found, f"Body does not match schema '{name}':\n  " + "\n  ".join(found)

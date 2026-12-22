"""Contract validation against the API's own published OpenAPI document.

The spec is fetched once per session; a response body is validated against a component schema with every
`$ref` resolved inside the same document, so the suite never carries a stale copy of the contract."""

from __future__ import annotations

from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError


class OpenApiContract:
    def __init__(self, spec: dict[str, Any]):
        self.spec = spec
        self.paths: dict[str, Any] = spec["paths"]
        self.schemas: dict[str, Any] = spec["components"]["schemas"]

    def validate(self, body: Any, schema_name: str) -> list[str]:
        """Return a list of violations (empty = conforms)."""
        if schema_name not in self.schemas:
            return [f"schema '{schema_name}' is not in the OpenAPI document"]
        root = {"$ref": f"#/components/schemas/{schema_name}", "components": self.spec["components"]}
        validator = Draft202012Validator(root)
        errors: list[ValidationError] = sorted(validator.iter_errors(body), key=lambda e: list(e.path))
        return [f"{'/'.join(str(p) for p in e.path) or '<root>'}: {e.message}" for e in errors]

    def assert_conforms(self, body: Any, schema_name: str) -> None:
        violations = self.validate(body, schema_name)
        assert not violations, f"Response does not conform to '{schema_name}':\n  " + "\n  ".join(violations)

    def operation(self, method: str, path: str) -> dict[str, Any]:
        return self.paths[path][method.lower()]

    def response_schema_name(self, method: str, path: str, status: int = 200) -> str | None:
        content = self.operation(method, path)["responses"].get(str(status), {}).get("content", {})
        ref = content.get("application/json", {}).get("schema", {}).get("$ref")
        return ref.rsplit("/", 1)[-1] if ref else None

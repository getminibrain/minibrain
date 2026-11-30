from typing import Any

UNSUPPORTED = frozenset(
    {"minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf", "minLength", "maxLength"}
)
NESTED_ONE = ("items", "additionalItems", "not")
NESTED_MANY = ("anyOf", "allOf", "oneOf", "prefixItems")
NESTED_NAMED = ("properties", "$defs", "definitions")


def is_object(schema: dict[str, Any]) -> bool:
    kind = schema.get("type")
    return kind == "object" or (isinstance(kind, list) and "object" in kind) or "properties" in schema


def children(schema: dict[str, Any]) -> list[dict[str, Any]]:
    found = [schema[name] for name in NESTED_ONE if isinstance(schema.get(name), dict)]
    for name in NESTED_MANY:
        found += [item for item in schema.get(name) or [] if isinstance(item, dict)]
    for name in NESTED_NAMED:
        found += [item for item in (schema.get(name) or {}).values() if isinstance(item, dict)]
    return found


def closed(schema: Any) -> Any:
    if not isinstance(schema, dict):
        return schema
    copied: dict[str, Any] = {}
    for name, value in schema.items():
        if name in UNSUPPORTED:
            continue
        if name in NESTED_ONE:
            copied[name] = closed(value)
        elif name in NESTED_MANY and isinstance(value, list):
            copied[name] = [closed(item) for item in value]
        elif name in NESTED_NAMED and isinstance(value, dict):
            copied[name] = {key: closed(item) for key, item in value.items()}
        else:
            copied[name] = value
    if is_object(copied):
        copied["additionalProperties"] = False
    return copied


def strict_ready(schema: dict[str, Any]) -> bool:
    if is_object(schema):
        names = set((schema.get("properties") or {}).keys())
        if schema.get("additionalProperties") is not False or set(schema.get("required") or []) != names:
            return False
    return all(strict_ready(child) for child in children(schema))

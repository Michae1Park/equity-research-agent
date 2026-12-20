import re

PRIVATE = "x-"
PATTERN = "x-pattern"
FORM = "x-form"
TYPES = {
    "string": str,
    "integer": int,
    "number": (int, float),
    "boolean": bool,
    "array": list,
    "object": dict,
    "null": type(None),
}


def public(schema):
    if isinstance(schema, dict):
        return {k: public(v) for k, v in schema.items() if not k.startswith(PRIVATE)}
    if isinstance(schema, list):
        return [public(v) for v in schema]
    return schema


def strict(schema: dict) -> dict:
    out = dict(schema)
    if out.get("type") == "object" and "properties" in out:
        out["properties"] = {k: strict(v) for k, v in out["properties"].items()}
        out.setdefault("additionalProperties", False)
    if isinstance(out.get("items"), dict):
        out["items"] = strict(out["items"])
    return out


def problems(value, schema: dict, path: str = "") -> list[str]:
    where = path or "arguments"
    types = schema.get("type")
    if types:
        allowed = types if isinstance(types, list) else [types]
        if not any(_is(value, t) for t in allowed):
            return [f"{where} must be {' or '.join(allowed)}, not {_kind(value)}"]
    if "enum" in schema and value not in schema["enum"]:
        return [f"{where} must be one of {schema['enum']}, not {value!r}"]
    if PATTERN in schema and isinstance(value, str) and not re.fullmatch(schema[PATTERN], value):
        form = schema.get(FORM, schema[PATTERN])
        return [f"{where} {value!r} is not in the expected form ({form})"]
    found = []
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        missing = [k for k in schema.get("required", []) if k not in value]
        if missing:
            found.append(f"{where} is missing {missing}")
        extra = schema.get("additionalProperties", True)
        for key, item in value.items():
            if key in properties:
                found += problems(item, properties[key], f"{path}.{key}" if path else key)
            elif extra is False:
                name = repr(f"{path}.{key}" if path else key)
                found.append(f"unknown argument {name}; allowed: {sorted(properties)}")
            elif isinstance(extra, dict):
                found += problems(item, extra, f"{path}.{key}" if path else key)
    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        for i, item in enumerate(value):
            found += problems(item, schema["items"], f"{where}[{i}]")
    return found


def _is(value, name: str) -> bool:
    if name in ("integer", "number") and isinstance(value, bool):
        return False
    return isinstance(value, TYPES[name])


def _kind(value) -> str:
    return next((n for n, t in TYPES.items() if _is(value, n)), type(value).__name__)

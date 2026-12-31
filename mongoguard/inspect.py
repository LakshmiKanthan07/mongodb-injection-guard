"""Schema checks and injection rules. Pure functions: no framework, no I/O.

A schema maps a path to {"methods": (...), "fields": {...}}. A field is "string", or
{"keys": (...), "operators": (...)} for an object that may use those query operators.
"""
import re

SERVER_JS = ("$where", "$function", "$accumulator", "$expr")
CODE = re.compile(r"this\.|sleep\s*\(|\breturn\b|function\s*\(|\|\||&&|==|dropDatabase|\bdb\.|"
                  r"\.match\s*\(|while\s*\(|union\s+select", re.I)
OPERATOR_TEXT = re.compile(r"[$&](ne|gt|gte|lt|lte|eq|in|nin|regex|where|or|and|exists|comment)\b|"
                           r"%(25)*24", re.I)
# Kinds that mean "wrong shape" rather than "looks like an attack".
FORMAT_ONLY = ("bad_method", "unknown_endpoint", "unknown_param", "type_mismatch", "bad_key")


def walk(value, depth=0):
    """Yield (key or None, value, depth) for every node."""
    items = value.items() if isinstance(value, dict) else (
        ((None, v) for v in value) if isinstance(value, list) else ())
    for key, child in items:
        yield key, child, depth + 1
        yield from walk(child, depth + 1)


def violations(record: dict, endpoints: dict) -> list[tuple[str, str]]:
    """Every way the body departs from its endpoint schema, as (kind, reason)."""
    endpoint, params = record["endpoint"], record["params"]
    schema = endpoints.get(endpoint)
    if schema is None:
        return [("unknown_endpoint", f"no schema for {endpoint}")]
    found = []
    if record["method"] not in schema["methods"]:
        found.append(("bad_method", f"{record['method']} not allowed on {endpoint}"))
    for field, value in params.items():
        expected = schema["fields"].get(field)
        if expected is None:
            found.append(("unknown_param", f"unexpected parameter '{field}'"))
            expected = {"keys": (), "operators": ()}  # still inspect its operators
        elif expected == "string" and not isinstance(value, str):
            found.append(("type_mismatch", f"'{field}' must be a string, got {type(value).__name__}"))
            expected = {"keys": (), "operators": ()}
        elif expected != "string" and not isinstance(value, dict):
            found.append(("type_mismatch", f"'{field}' must be an object, got {type(value).__name__}"))
        if expected == "string":
            continue
        for key, _, depth in walk(value):
            if key is None:
                continue
            if key.startswith("$"):
                if key not in expected["operators"]:
                    found.append(("bad_operator", f"{key} not permitted in '{field}'"))
            elif depth == 1 and expected["keys"] and key not in expected["keys"]:
                found.append(("bad_key", f"'{key}' is not a permitted key in '{field}'"))
    return found


def check(record: dict, endpoints: dict | None) -> list[tuple[str, str]]:
    """Rule hits as (rule_id, reason). With no schema every query operator is suspicious."""
    nodes = list(walk(record["params"]))
    keys = [k for k, _, _ in nodes if k and k.startswith("$")]
    text = "\n".join(v for _, v, _ in nodes if isinstance(v, str))
    hits = []
    if js := sorted(set(keys) & set(SERVER_JS)):
        hits.append(("server_js", f"server-side JavaScript operator {', '.join(js)}"))
    if CODE.search(text):
        hits.append(("code_in_string", "string contains script or database command syntax"))
    if OPERATOR_TEXT.search(text):
        hits.append(("operator_in_string", "string contains a plain or encoded query operator"))
    if endpoints is not None:
        # The schema decides which operators are legitimate here.
        hits += violations(record, endpoints)
    elif keys:
        hits.append(("operator", f"query operator {', '.join(sorted(set(keys)))}"))
    return hits

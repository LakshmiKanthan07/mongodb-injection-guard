"""Undo common encodings before feature extraction. Kept separate from augmentation."""
import re
from urllib.parse import parse_qsl, unquote_plus

UNICODE = re.compile(r"\\u([0-9a-fA-F]{4})")
BRACKETS = re.compile(r"^[\w$]+(\[[\w$]*\])+=")
MAX_DECODE = 3


def canonical_value(value):
    if isinstance(value, dict):
        keys = [canonical_value(k) for k in value]
        if not all(isinstance(k, str) for k in keys) or len(set(keys)) < len(keys):
            keys = list(value)  # decoding must never merge or drop a parameter
        return {k: canonical_value(v) for k, v in zip(keys, value.values())}
    if isinstance(value, list):
        return [canonical_value(v) for v in value]
    if not isinstance(value, str):
        return value
    for _ in range(MAX_DECODE):
        decoded = UNICODE.sub(lambda m: chr(int(m.group(1), 16)), unquote_plus(value)) \
            if "%" in value or "\\u" in value else value
        if decoded == value:
            break
        value = decoded
    return nest(parse_qsl(value, keep_blank_values=True)) if BRACKETS.match(value) else value


def nest(pairs) -> dict:
    """[("a[b]", "1")] -> {"a": {"b": "1"}}, with bounded size and depth."""
    tree: dict = {}
    for name, text in pairs[:100]:
        *path, last = [p for p in re.split(r"[\[\]]", name)[:10] if p] or [name]
        node = tree
        for part in path:
            if not isinstance(node.get(part), dict):
                node[part] = {}
            node = node[part]
        node[last] = text
    return tree


def canonicalise(record: dict) -> dict:
    return {**record, "params": canonical_value(record["params"])}

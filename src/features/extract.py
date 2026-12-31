"""The one feature function used by training, Spark and the middleware."""
import re

from mongoguard.inspect import CODE, OPERATOR_TEXT, SERVER_JS, walk
from mongoguard.inspect import violations as _violations
from src.features.schemas import ENDPOINTS

OPERATORS = ("$ne", "$gt", "$gte", "$lt", "$lte", "$eq", "$in", "$nin", "$regex", "$where", "$or",
             "$and", "$nor", "$not", "$exists", "$type", "$size", "$expr", "$function", "$elemMatch")
ENCODED = re.compile(r"%[0-9a-f]{2}|\\u[0-9a-f]{4}", re.I)


def violations(record: dict) -> list[tuple[str, str]]:
    """Departures from the demo application's schemas."""
    return _violations(record, ENDPOINTS)


def extract(record: dict, context: bool) -> dict[str, float]:
    """Numeric features. With context=False only the body is read."""
    nodes = list(walk(record["params"]))
    keys = [k for k, _, _ in nodes if k and k.startswith("$")]
    strings = [v for _, v, _ in nodes if isinstance(v, str)]
    text = "\n".join(strings)
    features = {f"op_{op[1:]}": keys.count(op) for op in OPERATORS}
    features.update(
        operators=len(keys),
        server_js=sum(k in SERVER_JS for k in keys),
        depth=max((d for _, _, d in nodes), default=0),
        objects=sum(isinstance(v, dict) for _, v, _ in nodes),
        arrays=sum(isinstance(v, list) for _, v, _ in nodes),
        pairs=sum(k is not None for k, _, _ in nodes),
        max_string=max(map(len, strings), default=0),
        mean_string=sum(map(len, strings)) / len(strings) if strings else 0,
        punctuation=sum(c in "'\";(){}[]|&=$" for c in text),
        code_tokens=len(CODE.findall(text)),
        operator_text=len(OPERATOR_TEXT.findall(text)),
        encoded=len(ENCODED.findall(text)),
    )
    if not context:
        return features

    kinds = [kind for kind, _ in violations(record)]
    for endpoint in ENDPOINTS:
        features[f"ctx_endpoint_{endpoint}"] = int(record["endpoint"] == endpoint)
    features["ctx_method_get"] = int(record["method"] == "GET")
    features["ctx_method_put"] = int(record["method"] == "PUT")
    for kind in ("type_mismatch", "bad_operator", "bad_key", "unknown_param"):
        features[f"ctx_{kind}"] = kinds.count(kind)
    return features

"""Offline operator variants for testing this project's own detector. Nothing here is executed or sent."""
import copy
import json
import random
import re
from urllib.parse import quote

from mongoguard.canonical import canonicalise
from src.features.extract import CODE, OPERATOR_TEXT, walk
from src.features.schemas import ENDPOINTS, RANGE

SWAPS = {"$ne": "", "$gt": "", "$gte": "", "$regex": ".*", "$nin": [], "$exists": True}
LOGICAL = ("$or", "$and", "$nor", "$not")
JS_REWRITES = [(r"sleep\s*\(", "sleep ("), (r"this\.(\w+)", r'this["\1"]'), (r"(?<![=!])==(?!=)", "==="),
               (r"return\s+true", "return !0"), (r"1\s*={2,3}\s*1", "2>1"), (r"\|\|", "|| /**/")]


def _clauses(node):
    """Every dict that holds a non-logical operator."""
    for _, value, _ in [(None, node, 0), *walk(node)]:
        if isinstance(value, dict) and any(k.startswith("$") and k not in LOGICAL for k in value):
            yield value


def _fields(params):
    return [k for k, v in params.items() if isinstance(v, dict) and v]


def substitution(params, rng):
    clauses = list(_clauses(params))
    if not clauses:
        return None
    clause = rng.choice(clauses)
    old = rng.choice([k for k in clause if k.startswith("$") and k not in LOGICAL])
    new = rng.choice([k for k in SWAPS if k not in clause])
    del clause[old]
    clause[new] = SWAPS[new]
    return params


def combination(params, rng):
    if not (fields := _fields(params)):
        return None
    field = rng.choice(fields)
    other = rng.choice([{"$exists": True}, {}, {"role": "admin"}])
    params[field] = {rng.choice(["$or", "$and"]): [params[field], other]}
    return params


def nesting(params, rng):
    if not (fields := _fields(params)):
        return None
    field = rng.choice(fields)
    value = params[field]
    params[field] = rng.choice([{"$not": {"$not": value}}, {"$and": [{"$and": [value]}]}, {"$or": [[value]]}])
    return params


def encoding(params, rng):
    fields = [k for k, v in params.items() if isinstance(v, (dict, str)) and v]
    if not fields:
        return None
    field = rng.choice(fields)
    value = params[field]
    text = value if isinstance(value, str) else json.dumps(value)
    if isinstance(value, dict) and rng.random() < 0.5:
        key, inner = next(iter(value.items()))
        params[field] = f"{field}[{key}]={quote(str(inner), safe='')}"
    elif rng.random() < 0.5:
        params[field] = quote(text, safe="")
    else:
        params[field] = "".join(f"\\u{ord(c):04x}" if c in "$'\"=|&;." else c for c in text)
    return params if params[field] != value else None


def js_form(params, rng):
    for holder, key in [(params, k) for k in params] + [(c, k) for c in _clauses(params) for k in c]:
        if isinstance(text := holder[key], str) and CODE.search(text):
            for pattern, repl in rng.sample(JS_REWRITES, len(JS_REWRITES)):
                if (new := re.sub(pattern, repl, text)) != text:
                    holder[key] = new
                    return params
    return None


MUTATIONS = {"substitution": substitution, "combination": combination, "nesting": nesting,
             "encoding": encoding, "js_form": js_form}
FAMILIES = (*MUTATIONS, "schema_conforming")


def has_signal(record) -> bool:
    """The variant still carries an operator or script once decoded."""
    nodes = list(walk(canonicalise(record)["params"]))
    text = "\n".join(v for _, v, _ in nodes if isinstance(v, str))
    return any(k and k.startswith("$") for k, _, _ in nodes) or bool(CODE.search(text) or OPERATOR_TEXT.search(text))


def mutate(record, names, rng) -> dict | None:
    params = copy.deepcopy(record["params"])
    for name in names:
        params = MUTATIONS[name](params, rng)
        if params is None:
            return None
    variant = {**record, "id": f"{record['id']}+{'+'.join(names)}", "params": params,
               "source": "adversarial", "mutation": "+".join(names), "generator": "variants_v1"}
    return variant if params != record["params"] and has_signal(variant) else None


def benign_variant(record, name, rng) -> dict | None:
    """Legitimate counterparts, so that "was mutated" does not mean "malicious"."""
    params = copy.deepcopy(record["params"])
    if name == "substitution":
        clauses = [c for c in _clauses(params) if any(k in RANGE for k in c)]
        if not clauses:
            return None
        clause = rng.choice(clauses)
        old = rng.choice([k for k in clause if k in RANGE])
        clause[{"$gt": "$gte", "$gte": "$gt", "$lt": "$lte", "$lte": "$lt"}[old]] = clause.pop(old)
    elif name == "encoding":
        fields = [k for k, v in params.items() if isinstance(v, str) and quote(v, safe="") != v]
        if not fields:
            return None
        field = rng.choice(fields)
        params[field] = quote(params[field], safe="")
    else:
        return None  # the schemas permit no legitimate form of the other mutations
    return {**record, "id": f"{record['id']}+{name}", "params": params, "source": "adversarial",
            "mutation": name, "generator": "variants_v1"}


# Attacks that satisfy the endpoint schema: (name, endpoint, field, value). N is a random number.
CONFORMING = [
    ("login_or", "/login", "username", "' || 'N'=='N"),
    ("login_return", "/login", "username", "adminN'; return true; var a='"),
    ("search_return", "/search", "query", "'; return true; var bN='"),
    ("search_loop", "/search", "query", "N; while(true){}"),
    ("name_probe", "/profile/update", "name", "x'; return this.password.length>N; var c='"),
    ("email_sleep", "/profile/update", "email", "aN@b.com' && sleep(5000) && '1"),
    ("category_match", "/products/filter", "category", "' && this.password.match(/^N/) && '"),
    ("price_all", "/products/filter", "price_range", {"$gte": "-N"}),
    ("role_any", "/search", "filters", {"role": {"$regex": ".*"}}),
    ("age_all", "/search", "filters", {"age": {"$gte": 0}}),
    ("status_all", "/search", "filters", {"status": {"$in": ["active", "closed", "pending", "deleted", "hidden"]}}),
    ("regex_dos", "/search", "filters", {"category": {"$regex": "^(a+)+$"}}),
]


def conforming_attacks(seed: int, per_template: int = 6) -> list[dict]:
    """Half of the templates go to training and half to testing, so test templates are unseen."""
    rng = random.Random(seed)
    order = rng.sample(range(len(CONFORMING)), len(CONFORMING))
    rows = []
    for rank, i in enumerate(order):
        name, endpoint, field, value = CONFORMING[i]
        for n in range(per_template):
            number = rng.randint(2, 9999)
            if isinstance(value, str):
                filled = value.replace("N", str(number))
            else:
                filled = {k: -number if v == "-N" else v for k, v in value.items()}
            rows.append({"id": f"sc_{name}_{n}", "family_id": f"sc_{name}", "source": "adversarial",
                         "endpoint": endpoint, "method": ENDPOINTS[endpoint]["methods"][0],
                         "params": {field: filled}, "label": 1, "mutation": "schema_conforming",
                         "template": name, "generator": "variants_v1", "seed": seed,
                         "split": "train" if rank % 2 else "test"})
    return rows


def make_variants(records: list[dict], seed: int) -> list[dict]:
    """Single-mutation variants of every row, keeping the parent's family and split."""
    rng = random.Random(seed)
    out = []
    for r in records:
        for name in MUTATIONS:
            variant = mutate(r, [name], rng) if r["label"] else (
                benign_variant(r, name, rng) if rng.random() < 0.2 else None)
            if variant:
                out.append(variant)
    return out + conforming_attacks(seed)


def make_combinations(records: list[dict], seed: int) -> list[dict]:
    """Two mutations at once on malicious test rows. Never used for training."""
    rng = random.Random(seed + 1)
    names = list(MUTATIONS)
    out = []
    for r in records:
        if r["label"] and r["split"] == "test":
            pair = rng.sample(names, 2)
            if variant := mutate(r, pair, rng):
                out.append(variant)
    return out

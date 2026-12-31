"""Build data/processed/dataset.jsonl: context enrichment, benign traffic, family splits.

Run: python -m src.data.build [--keep-markers]
"""
import argparse
import hashlib
import json
import random
import re
from collections import Counter, defaultdict

from src import config
from src.data.parse import mask_markers, parse_payload
from src.features.schemas import ENDPOINTS, RANGE

ALIASES = {"user": "username", "pass": "password", "price": "price_range"}
PLAIN = re.compile(r"[\w @.\-]*")


def _pick(key: str, options):
    """Stable pseudo-random choice from a string key."""
    return options[int(hashlib.sha256(key.encode()).hexdigest(), 16) % len(options)]


def enrich(value: dict | str, key: str) -> tuple[str, str, dict]:
    """Give a payload request context. It never sees the label."""
    if isinstance(value, dict):
        renamed = {ALIASES.get(k, k): v for k, v in value.items()}
        for endpoint, schema in ENDPOINTS.items():
            if renamed and len(renamed) == len(value) and set(renamed) <= set(schema["fields"]):
                return endpoint, _pick(key, schema["methods"]), renamed
        return "/search", _pick(key, ENDPOINTS["/search"]["methods"]), {"filters": value}
    endpoint = _pick(key, list(ENDPOINTS))
    schema = ENDPOINTS[endpoint]
    field = _pick(key + "field", [f for f, t in schema["fields"].items() if t == "string"])
    return endpoint, _pick(key, schema["methods"]), {field: value}


def benign_params(endpoint: str, rng: random.Random) -> dict:
    """One legitimate request, including operators the schema allows."""
    names = ["asha", "ravi", "meena", "john", "priya", "arun", "li", "o'brien"]
    words = ["laptop", "where to buy", "usb-c cable", "$5 deals", "men's shoes", "4k tv", "db book"]
    categories = ["books", "electronics", "toys", "grocery"]
    name = f"{rng.choice(names)}{rng.randint(1, 999)}"
    low = rng.randint(1, 500)
    bounds = {rng.choice(["$gt", "$gte"]): low, rng.choice(["$lt", "$lte"]): low + rng.randint(1, 900)}
    if rng.random() < 0.3:
        bounds.pop(rng.choice(list(bounds)))

    if endpoint == "/login":
        symbols = rng.choice(["", "!", "@#", "$", "_9"])
        return {"username": name, "password": f"{rng.choice(words).split()[0]}{low}{symbols}"}
    if endpoint == "/search":
        filters = {
            "status": rng.choice(["active", "closed", {"$in": ["active", "pending"]}]),
            "role": rng.choice(["admin", "member", {"$eq": "member"}]),
            "age": rng.choice([low % 80 + 18, {rng.choice(RANGE): low % 60 + 18},
                               {"$gt": low % 30 + 18, "$lt": low % 30 + 40}]),
            "category": rng.choice([rng.choice(categories), {"$regex": f"^{rng.choice('abet')}"}]),
            "last_login": {rng.choice(["$gte", "$lt"]): f"2023-0{rng.randint(1, 9)}-01"},
        }
        # The schema makes both parts optional: query only, filters only, or both.
        keys = rng.sample(sorted(filters), rng.choice([0, 1, 1, 2, 3]))
        params = {"query": rng.choice(words)} if not keys or rng.random() < 0.6 else {}
        if keys:
            params["filters"] = {k: filters[k] for k in keys}
        return params
    if endpoint == "/profile/update":
        fields = {"name": name.title(), "email": f"{name.replace(chr(39), '')}@example.com"}
        keys = rng.sample(sorted(fields), rng.randint(1, 2))
        return {"user_id": str(rng.randint(1000, 9999)), **{k: fields[k] for k in keys}}
    params = {"category": rng.choice(categories)}
    if rng.random() < 0.8:
        params["price_range"] = bounds
    return params


def shape(value):
    """Structure with ordinary values masked; unusual strings are kept (digits masked)."""
    if isinstance(value, dict):
        return {k: shape(v) for k, v in sorted(value.items())}
    if isinstance(value, list):
        return sorted({json.dumps(shape(v), sort_keys=True) for v in value})
    if isinstance(value, str):
        return "S" if PLAIN.fullmatch(value) else re.sub(r"\d+", "0", value.lower())
    return type(value).__name__


def _ngrams(text: str) -> set:
    text = re.sub(r"\d+", "0", re.sub(r"\s", "", text.lower()))
    return {text[i:i + 3] for i in range(max(1, len(text) - 2))}


def assign_families(records: list[dict], threshold: float = 0.8) -> None:
    """Same request shape, or near-duplicate original text, means same family."""
    parent = list(range(len(records)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i, j):
        parent[find(i)] = find(j)

    by_shape = {}
    for i, r in enumerate(records):
        key = json.dumps(shape(r["params"]), sort_keys=True)
        union(i, by_shape.setdefault(key, i))
    grams = [(i, _ngrams(r["_text"])) for i, r in enumerate(records) if "_text" in r]
    for n, (i, a) in enumerate(grams):
        for j, b in grams[n + 1:]:
            if len(a & b) / len(a | b) >= threshold:
                union(i, j)
    for i, r in enumerate(records):
        r["family_id"] = f"fam{find(i):05d}"


def assign_splits(records: list[dict], seed: int) -> None:
    """Whole families per split, filling whichever split is furthest below its share of each label."""
    families = defaultdict(list)
    for r in records:
        families[r["family_id"]].append(r)
    order = sorted(families)
    random.Random(seed).shuffle(order)
    order.sort(key=lambda f: -len(families[f]))
    totals = Counter(r["label"] for r in records)
    have = {s: Counter() for s in config.SPLITS}
    for fam in order:
        counts = Counter(r["label"] for r in families[fam])
        split = max(config.SPLITS, key=lambda s: sum(
            n * (config.SPLITS[s] - have[s][label] / totals[label]) for label, n in counts.items()))
        have[split] += counts
        for r in families[fam]:
            r["split"] = split


def build(mask: bool = True, seed: int = config.SEED) -> list[dict]:
    raw = json.loads(config.RAW_FILE.read_text(encoding="utf-8-sig"))
    records = []
    for i, row in enumerate(raw):
        text = mask_markers(row["text"]) if mask else row["text"]
        value, kind = parse_payload(text)
        endpoint, method, params = enrich(value, f"{seed}:{text}")
        records.append({"id": f"orig{i:04d}", "source": "original", "endpoint": endpoint,
                        "method": method, "params": params, "label": int(row["label"]),
                        "generator": f"original:{kind}", "seed": seed, "_text": text})

    # Benign traffic copies the endpoint/method mix of the malicious rows, so context alone
    # says nothing about the label.
    rng = random.Random(seed)
    mix = [(r["endpoint"], r["method"]) for r in records if r["label"] == 1]
    for i in range(len(mix) * config.BENIGN_PER_MALICIOUS):
        endpoint, method = mix[i % len(mix)]
        records.append({"id": f"benign{i:05d}", "source": "synthetic_benign", "endpoint": endpoint,
                        "method": method, "params": benign_params(endpoint, rng), "label": 0,
                        "generator": "benign_v2", "seed": seed})

    assign_families(records)
    assign_splits(records, seed)
    for r in records:
        r.pop("_text", None)
    return records


def stats(records: list[dict]) -> dict:
    def count(*keys):
        return {" | ".join(map(str, k)): n for k, n in
                sorted(Counter(tuple(r[x] for x in keys) for r in records).items())}

    by_context = defaultdict(Counter)
    for r in records:
        by_context[r["endpoint"], r["method"]][r["label"]] += 1
    labels = Counter(r["label"] for r in records)
    return {
        "rows": len(records),
        "families": len({r["family_id"] for r in records}),
        "source_label": count("source", "label"),
        "split_label": count("split", "label"),
        "endpoint_label": count("endpoint", "label"),
        "generator_label": count("generator", "label"),
        # Accuracy of the best guess from (endpoint, method) alone, against always guessing benign.
        "context_only_accuracy": round(sum(max(c.values()) for c in by_context.values()) / len(records), 4),
        "majority_accuracy": round(max(labels.values()) / len(records), 4),
    }


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("--keep-markers", action="store_true", help="leave the label-revealing words in")
    keep = args.parse_args().keep_markers
    records = build(mask=not keep)
    config.PROCESSED.mkdir(parents=True, exist_ok=True)
    suffix = "_unmasked" if keep else ""
    out = config.PROCESSED / f"dataset{suffix}.jsonl"
    out.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in records), encoding="utf-8")
    summary = {**stats(records), "sha256": hashlib.sha256(out.read_bytes()).hexdigest()}
    (config.PROCESSED / f"dataset{suffix}_stats.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))

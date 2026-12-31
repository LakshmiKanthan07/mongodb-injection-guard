"""Seeded synthetic MongoDB request logs. Row i is the same however the work is partitioned."""
import json
import random
import uuid
from datetime import datetime, timedelta, timezone

from src import config
from src.adversarial.variants import conforming_attacks, make_variants
from src.data.build import benign_params, build, shape
from src.features.schemas import ENDPOINTS

MALICIOUS_SHARE = 0.15
MALFORMED_SHARE = 0.005  # deliberately broken rows, for the validation step
DUPLICATE_SHARE = 0.005  # deliberately repeated request ids, for the cleaning step
EPOCH = datetime(2026, 1, 1, tzinfo=timezone.utc)


def attack_pool() -> list[dict]:
    """Malicious templates: original rows, their variants and schema-conforming attacks."""
    records = build()
    pool = [r for r in records if r["label"]] + [v for v in make_variants(records, config.SEED) if v["label"]]
    pool += conforming_attacks(config.SEED)
    return [{k: r[k] for k in ("endpoint", "method", "params", "family_id", "split")} for r in pool]


def log_row(i: int, pool: list[dict], seed: int = config.SEED) -> dict:
    rng = random.Random(seed * 1_000_003 + i)
    roll = rng.random()
    if roll < MALICIOUS_SHARE:
        base = pool[rng.randrange(len(pool))]
        endpoint, method, params = base["endpoint"], base["method"], base["params"]
        label, family, split = 1, base["family_id"], base["split"]
    else:
        endpoint = rng.choices(list(ENDPOINTS), weights=(40, 35, 10, 15))[0]
        method = rng.choice(ENDPOINTS[endpoint]["methods"])
        params, label, family, split = benign_params(endpoint, rng), 0, "", "generated"
    body = json.dumps(params, sort_keys=True)
    if rng.random() < MALFORMED_SHARE:
        body = body[: len(body) // 2]
    request_id = i - 1 if i and rng.random() < DUPLICATE_SHARE else i
    return {"request_id": f"r{request_id:09d}", "timestamp": EPOCH + timedelta(seconds=rng.randrange(30 * 86400)),
            "endpoint": endpoint, "method": method, "params": body, "label": label,
            "family_id": family, "split": split, "shape": json.dumps(shape(params), sort_keys=True)}


def write_part(frame, folder: str) -> None:
    frame.to_parquet(f"{folder}/part-{uuid.uuid4().hex}.parquet", index=False, coerce_timestamps="us")

"""The deployed detector: any rule hit blocks, and the model may block what the rules miss."""
import joblib
import numpy as np

from src import config
from src.detection.rules import check
from mongoguard.canonical import canonicalise
from src.features.extract import extract

MODEL_FILE = config.ROOT / "models/detector.joblib"


class Detector:
    def __init__(self, path=MODEL_FILE):
        # Our own file, written by src.detection.train. Never point this at an untrusted pickle.
        self.bundle = joblib.load(path) if path.exists() else None
        self.version = self.bundle["version"] if self.bundle else "rules-only"

    def decide(self, record: dict) -> dict:
        return self.decide_batch([record])[0]

    def decide_batch(self, records: list[dict]) -> list[dict]:
        records = [canonicalise(r) for r in records]
        hits = [check(r, context=True) for r in records]
        results = [{"rules": [rule for rule, _ in h], "reasons": [reason for _, reason in h],
                    "score": None, "model_version": self.version} for h in hits]
        b = self.bundle
        if b is None:  # safe fallback: any rule hit blocks
            return [{**r, "blocked": bool(r["rules"])} for r in results]
        if not records:
            return []
        rows = [extract(r, context=True) for r in records]
        scores = b["model"].predict_proba(np.array([[row[n] for n in b["features"]] for row in rows]))[:, 1]
        flags = np.array([[rule in r["rules"] for rule in b["rule_ids"]] for r in results], float)
        if b["strategy"] == "stacked":
            scores = b["stacker"].predict_proba(np.column_stack([flags, scores]))[:, 1]
            blocked = scores >= b["stack_threshold"]
        else:
            usable = set(b["rule_ids"] if b["strategy"] == "or" else b["precise_rules"])
            blocked = [s >= b["threshold"] or bool(usable & set(r["rules"])) for s, r in zip(scores, results)]
        return [{**r, "score": round(float(s), 4), "blocked": bool(x) or bool(r["rules"])}
                for r, s, x in zip(results, scores, blocked)]

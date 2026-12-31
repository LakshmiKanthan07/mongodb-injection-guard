"""Train the deployed hybrid on decoded input, with and without adversarial augmentation.

Of the models that serve every acceptance request, the one with the better clean validation F1
(mean over seeds) is deployed; test results are only reported. Run: python -m src.detection.train
"""
import hashlib
import json

import joblib
import numpy as np

from src import config
from src.adversarial.variants import make_combinations, make_variants
from src.data.build import build
from src.detection.detector import MODEL_FILE, Detector
from src.evaluation.run_detectors import SEEDS, run_seed, scores
from mongoguard.canonical import canonicalise

OPTIONS = ("decoded", "decoded_augmented")
# Ordinary requests the application must serve. A model that refuses one is not deployable.
ACCEPTANCE = [("/login", "POST", {"username": "asha", "password": "demo-pass-1"}),
              ("/search", "POST", {"filters": {"age": {"$gt": 20}}}),
              ("/search", "POST", {"filters": {"age": {"$gte": 20}}}),
              ("/search", "POST", {"query": "laptop"}),
              ("/profile/update", "PUT", {"user_id": "1001", "name": "Asha K"}),
              ("/products/filter", "POST", {"category": "books", "price_range": {"$lte": 10}})]


def refused(bundle) -> list:
    detector = Detector.__new__(Detector)
    detector.bundle, detector.version = bundle, "candidate"
    requests = [canonicalise({"endpoint": e, "method": m, "params": p}) for e, m, p in ACCEPTANCE]
    return [[r["endpoint"], r["params"]] for r, d in zip(requests, detector.decide_batch(requests)) if d["blocked"]]


def run(seed: int, option: str) -> tuple[dict, dict]:
    records = build(seed=seed)
    variants = make_variants(records, seed)
    # Augment training parents only, in the same decoded form the detector will see.
    extra = [v for v in variants if v["split"] == "train"] if option == "decoded_augmented" else []
    result = run_seed(seed, records=[canonicalise(r) for r in records + extra], explain=seed == config.SEED)
    clean = [canonicalise(r) for r in records]
    validation = [r for r in clean if r["split"] == "validation"]
    unseen = [canonicalise(v) for v in make_combinations(records, seed)]
    original = np.array([r["source"] == "original" for r in result["test"]])
    # Deployed policy: any rule hit blocks, the model may add to it.
    hybrid = result["preds"]["E6_hybrid"].astype(bool) | result["preds"]["rules_context"].astype(bool)
    metrics = {
        "validation_f1": scores([r["label"] for r in validation], result["predict"]("E6_hybrid", validation) | result["predict"]("rules_context", validation))["f1"],
        "test": scores(result["y"], hybrid),
        "test_original": scores(result["y"][original], hybrid[original]),
        "rules_test": scores(result["y"], result["preds"]["rules_context"]),
        "rules_test_original": scores(result["y"][original], result["preds"]["rules_context"][original]),
        "unseen_combination_recall": float((result["predict"]("E6_hybrid", unseen) | result["predict"]("rules_context", unseen)).mean()),
    }
    return metrics, result


def mean_std(values) -> list[float]:
    return [round(float(np.mean(values)), 4), round(float(np.std(values)), 4)]


if __name__ == "__main__":
    metrics = {option: [] for option in OPTIONS}
    kept = {}
    for option in OPTIONS:
        for seed in SEEDS:
            row, result = run(seed, option)
            metrics[option].append(row)
            if seed == config.SEED:
                kept[option] = result

    failures = {o: refused(kept[o]["bundle"]) for o in OPTIONS}
    chosen = max((o for o in OPTIONS if not failures[o]),
                 key=lambda o: np.mean([m["validation_f1"] for m in metrics[o]]))
    served = kept[chosen]
    bundle = served["bundle"]
    rows = [canonicalise(r) for r in served["test"]]
    bundle["version"] = f"hybrid-{bundle['strategy']}-" + hashlib.sha256(
        json.dumps([chosen, rows], sort_keys=True).encode()).hexdigest()[:8]
    MODEL_FILE.parent.mkdir(exist_ok=True)
    joblib.dump(bundle, MODEL_FILE)

    # The deployed code path must agree with the evaluated one.
    live = [d["blocked"] for d in Detector().decide_batch(served["test"])]
    assert live == (served["preds"]["E6_hybrid"].astype(bool) | served["preds"]["rules_context"].astype(bool)).tolist(), "deployed detector differs from evaluation"

    report = {
        "served": bundle["version"], "option": chosen, "selected_by": "best mean validation F1 among models that serve every acceptance request",
        "refused_acceptance_requests": failures,
        "base": served["info"]["E6_hybrid"]["base"], "seeds": SEEDS, "values": "[mean, std] over seeds",
        "options": {o: {
            "validation_f1": mean_std([m["validation_f1"] for m in metrics[o]]),
            "unseen_combination_recall": mean_std([m["unseen_combination_recall"] for m in metrics[o]]),
            **{part: {k: mean_std([m[part][k] for m in metrics[o]]) for k in ("precision", "recall", "f1", "fpr")}
               for part in ("test", "test_original", "rules_test", "rules_test_original")}} for o in OPTIONS},
    }
    (config.ROOT / "experiments/metrics/served_model.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report))

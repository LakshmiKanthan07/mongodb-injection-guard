"""E7 (unseen variants) and E8 (augmentation). Run: python -m src.evaluation.run_adversarial"""
import json
from collections import defaultdict

import numpy as np

from src import config
from src.adversarial.variants import FAMILIES, make_combinations, make_variants
from src.data.build import build
from src.evaluation.run_detectors import SEEDS, run_seed, scores
from mongoguard.canonical import canonicalise

DETECTORS = ("rules_context", "E4_xgb_payload", "E5_xgb_context", "E6_hybrid")


def measure(run, test_variants, combos, name) -> dict:
    """Recall per mutation family, false alarms, and clean-test F1 for one detector."""
    clean = scores(run["y"], run["predict"](name, run["test"]))
    out = {"clean_f1": clean["f1"], "clean_recall": clean["recall"], "clean_fpr": clean["fpr"]}
    by_id = {r["id"]: r for r in run["test"]}

    def parent_recall(rows):
        """Recall on the unmutated parents of these variants: the fair reference for the drop."""
        return float(run["predict"](name, [by_id[v["id"].split("+")[0]] for v in rows]).mean())
    for family in FAMILIES:
        rows = [v for v in test_variants if v["mutation"] == family and v["label"]]
        if rows:
            out[f"recall_{family}"] = float(run["predict"](name, rows).mean())
            if family != "schema_conforming":
                out[f"parent_recall_{family}"] = parent_recall(rows)
    out["recall_combinations"] = float(run["predict"](name, combos).mean())
    out["parent_recall_combinations"] = parent_recall(combos)
    benign = [v for v in test_variants if not v["label"]]
    out["benign_variant_fpr"] = float(run["predict"](name, benign).mean())
    return out


def run(seed: int):
    records = build(seed=seed)
    variants = make_variants(records, seed)
    combos = make_combinations(records, seed)
    train = [v for v in variants if v["split"] == "train"]
    test = [v for v in variants if v["split"] == "test"]
    results = {}

    def train_on(extra, rows=records):
        return run_seed(seed, records=rows + extra, explain=False)

    plain = train_on([])
    results["E7_no_augmentation"] = {n: measure(plain, test, combos, n) for n in DETECTORS}
    templates = defaultdict(list)
    for v in test:
        if v["mutation"] == "schema_conforming":
            templates[v["template"]].append(v)

    full = train_on(train)
    results["E8_all_families"] = {n: measure(full, test, combos, n) for n in DETECTORS}

    # Leave one family out: augment with the other families, test on the one never seen.
    lofo = {n: {} for n in DETECTORS}
    for family in FAMILIES:
        held = train_on([v for v in train if v["mutation"] != family])
        rows = [v for v in test if v["mutation"] == family and v["label"]]
        for n in DETECTORS:
            lofo[n][f"recall_{family}"] = float(held["predict"](n, rows).mean())
            lofo[n][f"clean_fpr_{family}"] = scores(held["y"], held["predict"](n, held["test"]))["fpr"]
    results["E8_leave_one_family_out"] = lofo

    # Canonicalisation alone: decode inputs, no augmentation.
    canon = train_on([], [canonicalise(r) for r in records])
    results["canonicalised_no_augmentation"] = {
        n: measure(canon, [canonicalise(v) for v in test], [canonicalise(v) for v in combos], n) for n in DETECTORS}

    counts = {f: sum(v["mutation"] == f and bool(v["label"]) for v in test) for f in FAMILIES}
    counts["combinations"] = len(combos)
    counts["benign_variants"] = sum(not v["label"] for v in test)
    per_template = {t: {c: float(m["predict"]("E6_hybrid", rows).mean())
                        for c, m in (("no_augmentation", plain), ("augmented", full))}
                    for t, rows in sorted(templates.items())}
    return results, counts, per_template, variants + combos


if __name__ == "__main__":
    runs = [run(s) for s in SEEDS]
    summary = {}
    for condition in runs[0][0]:
        summary[condition] = {
            name: {k: [round(float(np.mean([r[0][condition][name][k] for r in runs if k in r[0][condition][name]])), 4),
                       round(float(np.std([r[0][condition][name][k] for r in runs if k in r[0][condition][name]])), 4)]
                   for k in runs[0][0][condition][name]} for name in DETECTORS}
    templates = defaultdict(lambda: defaultdict(list))
    for _, _, per_template, _ in runs:
        for t, by_condition in per_template.items():
            for c, v in by_condition.items():
                templates[t][c].append(v)
    report = {
        "seeds": SEEDS, "values": "[mean, std] over seeds", "results": summary,
        "test_counts_by_seed": [r[1] for r in runs],
        "hybrid_recall_on_unseen_conforming_templates": {
            t: {**{c: round(float(np.mean(v)), 3) for c, v in by.items()}, "seeds_tested": len(by["augmented"])}
            for t, by in sorted(templates.items())},
    }
    (config.ROOT / "experiments/metrics/adversarial.json").write_text(json.dumps(report, indent=2))
    (config.ROOT / "data/adversarial/variants_seed42.jsonl").write_text(
        "".join(json.dumps(v, sort_keys=True) + "\n" for v in runs[0][3]), encoding="utf-8")

    for name in DETECTORS:
        print(f"\n{name}")
        for condition, values in summary.items():
            print(f"  {condition:31}", " ".join(f"{k.replace('recall_', 'R:')}={v[0]:.2f}"
                                             for k, v in values[name].items() if not k.startswith(("clean_fpr_", "parent_"))))
        held = summary["E8_leave_one_family_out"][name]
        print("  held-out clean FPR", round(float(np.mean([v[0] for k, v in held.items() if k.startswith('clean_fpr')])), 3))
    print(report["test_counts_by_seed"][0])
    for t, v in report["hybrid_recall_on_unseen_conforming_templates"].items():
        print(f"  {t:16}{v}")

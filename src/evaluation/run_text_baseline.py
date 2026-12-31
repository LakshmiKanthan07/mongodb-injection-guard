"""E9/E10: character n-gram baseline, to test whether the hand-made features are the weak point.

E9 reads only the decoded body; E10 adds the context features. Same rows, splits, seeds,
grouped cross-validation and threshold rule as E1-E6. Run: python -m src.evaluation.run_text_baseline
"""
import json

import numpy as np
from scipy.sparse import csr_matrix, hstack
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GridSearchCV, StratifiedGroupKFold

from src import config
from src.adversarial.variants import FAMILIES, make_combinations, make_variants
from src.data.build import build
from src.evaluation.run_detectors import SEEDS, pick_threshold, scores
from mongoguard.canonical import canonicalise
from src.features.extract import extract


def body(record) -> str:
    return json.dumps(canonicalise(record)["params"], sort_keys=True)


def context_matrix(records):
    rows = [extract(canonicalise(r), True) for r in records]
    names = [n for n in rows[0] if n.startswith("ctx_")]
    return csr_matrix(np.array([[row[n] for n in names] for row in rows], float))


def run(seed: int) -> dict:
    records = build(seed=seed)
    part = {s: [r for r in records if r["split"] == s] for s in config.SPLITS}
    y = {s: np.array([r["label"] for r in rows]) for s, rows in part.items()}
    groups = [r["family_id"] for r in part["train"]]
    variants = [v for v in make_variants(records, seed) if v["split"] == "test" and v["label"]]
    combos = make_combinations(records, seed)
    vectorizer = TfidfVectorizer(analyzer="char", ngram_range=(2, 4), min_df=2, sublinear_tf=True)
    vectorizer.fit([body(r) for r in part["train"]])
    out = {}
    for name, context in (("E9_ngram_payload", False), ("E10_ngram_context", True)):
        def matrix(rows):
            x = vectorizer.transform([body(r) for r in rows])
            return hstack([x, context_matrix(rows)]).tocsr() if context else x

        search = GridSearchCV(LogisticRegression(class_weight="balanced", max_iter=2000), {"C": [0.1, 1, 10]},
                              scoring="f1", cv=StratifiedGroupKFold(5, shuffle=True, random_state=seed))
        model = search.fit(matrix(part["train"]), y["train"], groups=groups).best_estimator_
        threshold = pick_threshold(y["validation"], model.predict_proba(matrix(part["validation"]))[:, 1])

        def predict(rows):
            return model.predict_proba(matrix(rows))[:, 1] >= threshold

        pred = predict(part["test"])
        original = np.array([r["source"] == "original" for r in part["test"]])
        out[name] = {"all": scores(y["test"], pred), "original": scores(y["test"][original], pred[original]),
                     "variant_recall": {f: float(predict(rows).mean()) for f in FAMILIES
                                        if (rows := [v for v in variants if v["mutation"] == f])}}
        out[name]["variant_recall"]["combinations"] = float(predict(combos).mean())
    return out


if __name__ == "__main__":
    runs = [run(s) for s in SEEDS]

    def stat(values):
        return [round(float(np.mean(values)), 4), round(float(np.std(values)), 4)]

    report = {"seeds": SEEDS, "values": "[mean, std] over seeds", "results": {
        name: {part: {m: stat([r[name][part][m] for r in runs]) for m in ("precision", "recall", "f1", "fpr")}
               for part in ("all", "original")}
        | {"variant_recall": {f: stat([r[name]["variant_recall"][f] for r in runs if f in r[name]["variant_recall"]])
                              for f in runs[0][name]["variant_recall"]}}
        for name in runs[0]}}
    (config.ROOT / "experiments/metrics/text_baseline.json").write_text(json.dumps(report, indent=2))
    for name, r in report["results"].items():
        print(name, "all", r["all"]["f1"], r["all"]["fpr"], "original", r["original"]["f1"], r["original"]["fpr"])
        print("  variants", {f: v[0] for f, v in r["variant_recall"].items()})

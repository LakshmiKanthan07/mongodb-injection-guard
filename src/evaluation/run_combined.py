"""E11/E12: character n-grams plus the structural features, without and with context.

Tests the context claim against the strongest inputs we have. Same rows, splits, seeds, grouped
cross-validation and threshold rule as E1-E10. Run: python -m src.evaluation.run_combined
"""
import json

import numpy as np
from scipy.sparse import csr_matrix, hstack
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GridSearchCV, StratifiedGroupKFold
from sklearn.preprocessing import MaxAbsScaler

from src import config
from src.data.build import build
from src.evaluation.run_detectors import SEEDS, bootstrap_delta, matrix, pick_threshold, scores
from src.evaluation.run_text_baseline import body
from mongoguard.canonical import canonicalise

MODELS = (("E11_combined_payload", False), ("E12_combined_context", True))


def run(seed: int) -> dict:
    records = build(seed=seed)
    part = {s: [canonicalise(r) for r in records if r["split"] == s] for s in config.SPLITS}
    y = {s: np.array([r["label"] for r in rows]) for s, rows in part.items()}
    groups = [r["family_id"] for r in part["train"]]
    text = TfidfVectorizer(analyzer="char", ngram_range=(2, 4), min_df=2, sublinear_tf=True)
    text.fit([body(r) for r in part["train"]])
    preds = {}
    for name, context in MODELS:
        scaler = MaxAbsScaler().fit(matrix(part["train"], context)[0])

        def inputs(rows):
            structure = csr_matrix(scaler.transform(matrix(rows, context)[0]))
            return hstack([text.transform([body(r) for r in rows]), structure]).tocsr()

        search = GridSearchCV(LogisticRegression(class_weight="balanced", max_iter=5000), {"C": [0.1, 1, 10]},
                              scoring="f1", cv=StratifiedGroupKFold(5, shuffle=True, random_state=seed))
        model = search.fit(inputs(part["train"]), y["train"], groups=groups).best_estimator_
        threshold = pick_threshold(y["validation"], model.predict_proba(inputs(part["validation"]))[:, 1])
        preds[name] = (model.predict_proba(inputs(part["test"]))[:, 1] >= threshold).astype(int)
    return {"preds": preds, "y": y["test"], "test": part["test"]}


if __name__ == "__main__":
    runs = [run(s) for s in SEEDS]

    def stat(name, metric, original):
        values = []
        for r in runs:
            keep = np.array([not original or row["source"] == "original" for row in r["test"]])
            values.append(scores(r["y"][keep], r["preds"][name][keep])[metric])
        return [round(float(np.mean(values)), 4), round(float(np.std(values)), 4)]

    report = {"seeds": SEEDS, "values": "[mean, std] over seeds", "results": {
        name: {part: {m: stat(name, m, part == "original") for m in ("precision", "recall", "f1", "fpr")}
               for part in ("all", "original")} for name, _ in MODELS},
        "context_f1_delta_ci95": {f"seed{s}": bootstrap_delta(r, MODELS[0][0], MODELS[1][0])
                                  for s, r in zip(SEEDS, runs)}}
    (config.ROOT / "experiments/metrics/combined.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report))

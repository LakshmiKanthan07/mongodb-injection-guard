"""Experiments E1-E6 over several seeds. Run: python -m src.evaluation.run_detectors"""
import hashlib
import json
import platform
from collections import Counter, defaultdict

import numpy as np
import sklearn
import xgboost
from sklearn.ensemble import RandomForestClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GridSearchCV, StratifiedGroupKFold, cross_val_predict
from xgboost import XGBClassifier

from src import config
from src.data.build import build
from src.detection.rules import check
from src.features.extract import extract

SEEDS = (42, 43, 44, 45, 46)
FPR_LIMIT = 0.05
HIGH_PRECISION = 0.95
ABLATIONS = {"endpoint_method": ("ctx_endpoint", "ctx_method"), "type_mismatch": ("ctx_type",),
             "operator_permission": ("ctx_bad_operator",), "keys_and_params": ("ctx_bad_key", "ctx_unknown")}


def scores(y, pred) -> dict:
    y, pred = np.asarray(y), np.asarray(pred).astype(int)
    tp, fp = int(((y == 1) & (pred == 1)).sum()), int(((y == 0) & (pred == 1)).sum())
    fn, tn = int(((y == 1) & (pred == 0)).sum()), int(((y == 0) & (pred == 0)).sum())
    return {"precision": tp / (tp + fp) if tp + fp else 0.0, "recall": tp / (tp + fn) if tp + fn else 0.0,
            "f1": 2 * tp / (2 * tp + fp + fn) if tp else 0.0, "fpr": fp / (fp + tn) if fp + tn else 0.0,
            "tp": tp, "fp": fp, "fn": fn, "tn": tn}


def pick_threshold(y, prob) -> float:
    """Best F1 among thresholds within the FPR limit; if none is, the lowest-FPR one."""
    def rank(t):
        s = scores(y, prob >= t)
        return (s["fpr"] <= FPR_LIMIT, s["f1"] if s["fpr"] <= FPR_LIMIT else -s["fpr"])
    return float(max(np.unique([*prob.tolist(), 0.5]), key=rank))


def matrix(records, context, drop=()):
    rows = [extract(r, context) for r in records]
    names = [n for n in rows[0] if not n.startswith(tuple(drop) or ("\0",))]
    return np.array([[row[n] for n in names] for row in rows], dtype=float), names


def fit(kind, x, y, groups, seed):
    if kind == "rf":
        model = RandomForestClassifier(n_estimators=200, class_weight="balanced", random_state=seed)
        grid = {"max_depth": [4, 8, None], "min_samples_leaf": [1, 3]}
    else:
        model = XGBClassifier(n_estimators=200, random_state=seed, n_jobs=1, eval_metric="logloss",
                              scale_pos_weight=(y == 0).sum() / (y == 1).sum())
        grid = {"max_depth": [2, 4, 6], "learning_rate": [0.05, 0.2]}
    cv = StratifiedGroupKFold(5, shuffle=True, random_state=seed)
    search = GridSearchCV(model, grid, scoring="f1", cv=cv, n_jobs=-1).fit(x, y, groups=groups)
    return search.best_estimator_, search.best_params_, cv


def run_seed(seed: int, mask: bool = True, records: list | None = None, explain: bool = True):
    """Train on the "train" rows and test on the "test" rows of records (built from seed if not given)."""
    records = records or build(mask=mask, seed=seed)
    part = {s: [r for r in records if r["split"] == s] for s in config.SPLITS}
    y = {s: np.array([r["label"] for r in rows]) for s, rows in part.items()}
    groups = [r["family_id"] for r in part["train"]]
    preds, val_f1, info, fitted = {}, {}, {}, {}
    preds["baseline_flag_everything"] = np.ones(len(part["test"]), bool)

    for name, context in (("E1_rules_payload", False), ("rules_context", True)):
        preds[name] = np.array([bool(check(r, context)) for r in part["test"]])

    for name, kind, context in (("E2_rf_payload", "rf", False), ("E3_rf_context", "rf", True),
                                ("E4_xgb_payload", "xgb", False), ("E5_xgb_context", "xgb", True)):
        x = {s: matrix(rows, context)[0] for s, rows in part.items()}
        names = matrix(part["train"][:1], context)[1]
        model, params, cv = fit(kind, x["train"], y["train"], groups, seed)
        val_prob = model.predict_proba(x["validation"])[:, 1]
        threshold = pick_threshold(y["validation"], val_prob)
        preds[name] = model.predict_proba(x["test"])[:, 1] >= threshold
        val_f1[name] = scores(y["validation"], val_prob >= threshold)["f1"]
        info[name] = {"params": params, "threshold": threshold}
        fitted[name] = (model, x, names, cv, threshold)

    # E6: the context model that did best on validation, combined with the context rules.
    base = max(("E3_rf_context", "E5_xgb_context"), key=val_f1.get)
    model, x, names, cv, threshold = fitted[base]
    hits = {s: [{rule for rule, _ in check(r, True)} for r in rows] for s, rows in part.items()}
    rule_ids = sorted(set().union(*hits["train"]))
    flags = {s: np.array([[rule in h for rule in rule_ids] for h in hs], float) for s, hs in hits.items()}
    precise = [i for i, _ in enumerate(rule_ids)
               if y["train"][flags["train"][:, i] == 1].mean() >= HIGH_PRECISION]
    prob = {s: model.predict_proba(x[s])[:, 1] for s in part}
    oof = cross_val_predict(model, x["train"], y["train"], groups=groups, cv=cv, method="predict_proba")[:, 1]
    stacker = LogisticRegression(class_weight="balanced", max_iter=1000).fit(
        np.column_stack([flags["train"], oof]), y["train"])
    stacked = {s: stacker.predict_proba(np.column_stack([flags[s], prob[s]]))[:, 1] for s in part}
    stack_t = pick_threshold(y["validation"], stacked["validation"])

    def hybrid(s):
        return {"or": flags[s].any(1) | (prob[s] >= threshold),
                "precise_rules_then_ml": flags[s][:, precise].any(1) | (prob[s] >= threshold),
                "stacked": stacked[s] >= stack_t}

    def on_validation(strategy):
        s = scores(y["validation"], hybrid("validation")[strategy])
        return (s["fpr"] <= FPR_LIMIT, s["f1"] if s["fpr"] <= FPR_LIMIT else -s["fpr"])

    strategy = max(("precise_rules_then_ml", "stacked", "or"), key=on_validation)
    preds["E6_hybrid"] = hybrid("test")[strategy]
    info["E6_hybrid"] = {"base": base, "strategy": strategy, "precise_rules": [rule_ids[i] for i in precise]}
    bundle = {"model": model, "features": names, "threshold": threshold, "strategy": strategy,
              "stacker": stacker, "stack_threshold": stack_t, "rule_ids": rule_ids,
              "precise_rules": [rule_ids[i] for i in precise], "seed": seed}

    def predict(name, rows):
        """Verdicts of a trained detector on any rows."""
        if name in ("E1_rules_payload", "rules_context"):
            return np.array([bool(check(r, name == "rules_context")) for r in rows])
        if name != "E6_hybrid":
            m, _, _, _, t = fitted[name]
            return m.predict_proba(matrix(rows, name.endswith("context"))[0])[:, 1] >= t
        p = model.predict_proba(matrix(rows, True)[0])[:, 1]
        f = np.array([[rule in {i for i, _ in check(r, True)} for rule in rule_ids] for r in rows], float)
        if strategy == "stacked":
            return stacker.predict_proba(np.column_stack([f, p]))[:, 1] >= stack_t
        used = f if strategy == "or" else f[:, precise]
        return used.any(1) | (p >= threshold)

    assert (predict("E6_hybrid", part["test"]) == preds["E6_hybrid"]).all()
    if not explain:
        return {"test": part["test"], "y": y["test"], "preds": preds, "predict": predict}

    # Ablation of context feature groups, using the chosen model family.
    ablation = {}
    for group, prefixes in ABLATIONS.items():
        xa = {s: matrix(rows, True, prefixes)[0] for s, rows in part.items()}
        m = type(model)(**model.get_params()).fit(xa["train"], y["train"])
        t = pick_threshold(y["validation"], m.predict_proba(xa["validation"])[:, 1])
        ablation[group] = scores(y["test"], m.predict_proba(xa["test"])[:, 1] >= t)["f1"]
    importance = permutation_importance(model, x["validation"], y["validation"], scoring="f1",
                                        n_repeats=10, random_state=seed)
    ablation_base = scores(y["test"], prob["test"] >= threshold)["f1"]

    return {"records": records, "test": part["test"], "y": y["test"], "preds": preds, "info": info,
            "ablation": {g: ablation_base - f for g, f in ablation.items()},
            "importance": dict(zip(names, importance.importances_mean)), "bundle": bundle, "predict": predict}


def bootstrap_delta(run, a, b, n=2000):
    """95% interval of F1(b) - F1(a), resampling whole test families."""
    families = defaultdict(list)
    for i, r in enumerate(run["test"]):
        families[r["family_id"]].append(i)
    groups, rng = list(families.values()), np.random.default_rng(config.SEED)
    deltas = []
    for _ in range(n):
        idx = np.concatenate([groups[j] for j in rng.integers(0, len(groups), len(groups))])
        deltas.append(scores(run["y"][idx], run["preds"][b][idx])["f1"]
                      - scores(run["y"][idx], run["preds"][a][idx])["f1"])
    return [round(float(v), 4) for v in np.percentile(deltas, [2.5, 97.5])]


def summarise(runs):
    out = {}
    for name in runs[0]["preds"]:
        out[name] = {}
        for part in ("all", "original", "synthetic_benign"):
            per_seed = []
            for run in runs:
                keep = np.array([part == "all" or r["source"] == part for r in run["test"]])
                per_seed.append(scores(run["y"][keep], run["preds"][name][keep]))
            metrics = ("fpr",) if part == "synthetic_benign" else ("precision", "recall", "f1", "fpr")
            out[name][part] = {m: [round(float(np.mean([s[m] for s in per_seed])), 4),
                                   round(float(np.std([s[m] for s in per_seed])), 4)] for m in metrics}
        out[name]["confusion_by_seed"] = [{k: scores(r["y"], r["preds"][name])[k] for k in ("tp", "fp", "fn", "tn")}
                                          for r in runs]
    return out


def mean_of(runs, key):
    return {k: round(float(np.mean([r[key][k] for r in runs])), 4) for k in runs[0][key]}


if __name__ == "__main__":
    runs = [run_seed(s) for s in SEEDS]
    first = runs[0]
    errors = Counter()
    for run in runs:
        for r, label, p in zip(run["test"], run["y"], run["preds"]["E6_hybrid"]):
            if label != p:
                errors["false_positive" if p else "false_negative", r["source"], json.dumps(r["params"])[:120]] += 1
    report = {
        "seeds": SEEDS, "fpr_limit": FPR_LIMIT, "values": "[mean, std] over seeds",
        "data_sha256": hashlib.sha256(json.dumps(first["records"], sort_keys=True).encode()).hexdigest(),
        "versions": {"python": platform.python_version(), "scikit-learn": sklearn.__version__,
                     "xgboost": xgboost.__version__},
        "results": summarise(runs),
        "unmasked_results": summarise([run_seed(s, mask=False) for s in SEEDS]),
        "choices": [r["info"] for r in runs],
        "context_f1_delta_ci95": {f"seed{s}": {
            "rf": bootstrap_delta(r, "E2_rf_payload", "E3_rf_context"),
            "xgb": bootstrap_delta(r, "E4_xgb_payload", "E5_xgb_context")} for s, r in zip(SEEDS, runs)},
        "ablation_f1_drop": mean_of(runs, "ablation"),
        "permutation_importance": dict(sorted(mean_of(runs, "importance").items(), key=lambda kv: -kv[1])[:10]),
    }
    out = config.ROOT / "experiments/metrics/detectors.json"
    out.write_text(json.dumps(report, indent=2))
    # Quotes dataset rows, so it goes to the logs folder, which is not committed.
    (config.ROOT / "experiments/logs/hybrid_errors.json").write_text(json.dumps(
        [{"type": t, "source": s, "params": p, "seeds": n} for (t, s, p), n in errors.most_common(25)], indent=2))

    for title in ("results", "unmasked_results"):
        print(f"\n{title}: {'':12}F1 all        FPR all       F1 original   FPR original")
        for name, r in report[title].items():
            cells = [r["all"]["f1"], r["all"]["fpr"], r["original"]["f1"], r["original"]["fpr"]]
            print(f"{name:20}" + "  ".join(f"{m:.3f}±{d:.3f}" for m, d in cells))
    for key in ("choices", "context_f1_delta_ci95", "ablation_f1_drop", "permutation_importance"):
        print(key, report[key])

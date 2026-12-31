"""Report figures from saved metrics only. Run: python -m scripts.make_figures"""
import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from src import config

OUT = config.ROOT / "docs/figures"
BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
LABELS = {"baseline_flag_everything": "Flag\neverything", "E1_rules_payload": "Rules\npayload",
          "rules_context": "Rules\ncontext", "E2_rf_payload": "RF\npayload", "E3_rf_context": "RF\ncontext",
          "E4_xgb_payload": "XGB\npayload", "E5_xgb_context": "XGB\ncontext", "E6_hybrid": "Hybrid"}


def load(name):
    path = config.ROOT / f"experiments/metrics/{name}.json"
    return json.loads(path.read_text()) if path.exists() else None


def save(fig, name):
    fig.tight_layout()
    fig.savefig(OUT / f"{name}.png", dpi=200)
    plt.close(fig)
    print(name)


def axes(title, ylabel, size=(9, 4.2)):
    fig, ax = plt.subplots(figsize=size)
    ax.set_title(title, loc="left", fontsize=11)
    ax.set_ylabel(ylabel)
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", color="#dddddd", linewidth=0.6)
    ax.set_axisbelow(True)
    return fig, ax


def grouped(ax, groups, series):
    x, width = np.arange(len(groups)), 0.8 / len(series)
    for i, (label, values, errors, colour) in enumerate(series):
        ax.bar(x + (i - (len(series) - 1) / 2) * width, values, width * 0.92, yerr=errors, label=label,
               color=colour, error_kw={"linewidth": 0.8})
    ax.set_xticks(x, groups, fontsize=8)
    ax.set_ylim(0, 1.08)
    ax.legend(frameon=False, ncols=len(series), fontsize=8, loc="upper center", bbox_to_anchor=(0.5, -0.14))


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    if data := load("detectors"):
        keys = [k for k in LABELS if k in data["results"]]
        for metric, title in (("f1", "F1 on held-out families"), ("fpr", "False-positive rate")):
            fig, ax = axes(f"{title} (mean and std of 5 seeds)", metric.upper())
            grouped(ax, [LABELS[k] for k in keys], [
                (label, [data["results"][k][part][metric][0] for k in keys],
                 [data["results"][k][part][metric][1] for k in keys], colour)
                for label, part, colour in (("All test rows", "all", BLUE), ("Original rows only", "original", ORANGE))])
            save(fig, f"detectors_{metric}")
        drop = data["ablation_f1_drop"]
        fig, ax = axes("Ablation: F1 lost when a context group is removed", "drop in F1", (7, 3.4))
        ax.bar([k.replace("_", "\n") for k in drop], list(drop.values()), color=BLUE, width=0.6)
        save(fig, "ablation")
        top = list(data["permutation_importance"].items())[:10][::-1]
        fig, ax = axes("Permutation importance on validation data", "", (7, 4))
        ax.barh([k for k, _ in top], [v for _, v in top], color=BLUE)
        ax.set_xlabel("drop in F1")
        save(fig, "importance")
    if data := load("adversarial"):
        families = ["substitution", "combination", "nesting", "encoding", "js_form", "schema_conforming", "combinations"]
        r = data["results"]
        fig, ax = axes("XGBoost with context: recall on variants", "recall")
        grouped(ax, [f.replace("_", "\n") for f in families], [
            (label, [r[c]["E5_xgb_context"].get(f"recall_{f}", [np.nan])[0] for f in families], None, colour)
            for label, c, colour in (("No augmentation", "E7_no_augmentation", BLUE),
                                     ("Augmented, family seen", "E8_all_families", ORANGE),
                                     ("Augmented, family held out", "E8_leave_one_family_out", AQUA))])
        save(fig, "robustness")
    if (data := load("spark")) and data["sizes"]:
        sizes = sorted(map(int, data["sizes"]))
        for key, title, ylabel, name in (("total_seconds", "Batch processing time", "seconds", "spark_time"),
                                         ("records_per_second", "Throughput", "records per second", "spark_throughput")):
            fig, ax = axes(f"{title}: one Windows laptop, not a cluster", ylabel, (7, 4))
            for engine, label, colour in (("spark", "PySpark, all cores", BLUE), ("pandas", "pandas, one process", ORANGE)):
                values = [data["sizes"][str(n)][engine][key] for n in sizes]
                ax.plot(sizes, [v[0] if isinstance(v, list) else v for v in values], "o-", label=label, color=colour)
            ax.set_xlabel("log records")
            ax.set_ylim(bottom=0)
            ax.legend(frameon=False)
            save(fig, name)
        if data["speedup"]:
            cores = sorted(map(int, data["speedup"]))
            base = data["speedup"][str(cores[0])]["total_seconds"][0]
            fig, ax = axes(f"Speed-up over one core, 100,000 records", "speed-up", (7, 4))
            ax.plot(cores, [base / data["speedup"][str(c)]["total_seconds"][0] for c in cores], "o-", color=BLUE, label="measured")
            ax.plot(cores, [c / cores[0] for c in cores], ":", color=ORANGE, label="ideal")
            ax.set_xlabel("cores")
            ax.legend(frameon=False)
            save(fig, "spark_speedup")
        if quality := data.get("quality_by_training_size"):
            fig, ax = axes("Detection F1 by training-log size", "F1", (7, 4))
            for mode, colour in (("payload", BLUE), ("context", ORANGE)):
                ax.semilogx([q["training_rows"] for q in quality], [q[mode]["f1"] for q in quality], "o-", color=colour, label=mode)
            ax.set_xlabel("training rows")
            ax.set_ylim(0, 1.05)
            ax.legend(frameon=False)
            save(fig, "spark_quality")

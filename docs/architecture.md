# Architecture

```mermaid
flowchart TB
  subgraph Offline
    R[data/raw: original 400 rows] --> P[parse without eval] --> E[enrich with context]
    B[seeded benign traffic] --> E
    E --> F[family grouping and split]
    F --> T[train: rules, RF, XGBoost, hybrid]
    V[variant generator] --> T
    T --> M[(models/detector.joblib)]
  end
  subgraph Batch
    G[seeded log generator] --> S1[workers write Parquet]
    S1 --> S2[ingest, validate, deduplicate]
    S2 --> S3[decode, extract, score in batches]
    S3 --> S4[export features and aggregate]
    M --> S3
  end
  subgraph Online
    C[client] --> L[size, depth and JSON checks] --> D[decode, extract, rules, model]
    D -->|blocked| X[403 and log]
    D -->|passed| H[handler rebuilds a safe query] --> DB[(MongoDB)]
    D -->|wrong shape only| Y[400 and log]
    M --> D
  end
  DB --> UI[dashboard]
  S4 --> J[(experiments/metrics)] --> UI
```

## Single implementations
| Concern | File |
|---|---|
| Endpoint schemas | `src/features/schemas.py` |
| Features and schema violations | `src/features/extract.py`, `mongoguard/inspect.py` |
| Decoding | `mongoguard/canonical.py` |
| Rules | `mongoguard/inspect.py` |
| Deployed verdict (middleware and Spark) | `src/detection/detector.py` |

Training never happens on a request. The middleware and Spark workers load the saved model.

## Decisions
| Choice | Alternative | Why |
|---|---|---|
| Flask | Node/Express | One language; the middleware calls the same `extract` as training |
| Split by family | Random split | Near-duplicates would otherwise appear in train and test |
| PyArrow file I/O inside Spark workers | `winutils.exe` or WSL | No unofficial binaries; Spark's own file layer needs them on Windows |
| Plain JavaScript and Plotly served by Flask | React | No build step or CDN; works offline |
| Block on any rule, model on top | Model with high-precision rules only | That let 10 of 44 original attacks through; the price is more false alarms |
| Rules in a separate package `mongoguard` | Rules inside the demo | Usable by other apps; the model is tied to the demo endpoints, so it stays outside |

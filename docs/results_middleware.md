# Middleware results (RQ3), 2026-12-29

Run: `python -m src.detection.train`, then `python -m scripts.measure_latency`.
Numbers: `experiments/metrics/latency.json`, `served_model.json`.

## Design
`mongoguard` reads the request strictly (size and depth limits, JSON only, decoded), then the detector
runs. **Any rule hit blocks; the XGBoost model may block what the rules miss.** A request that is only
the wrong shape gets 400, anything that looks like an attack gets 403. Handlers rebuild database queries
from validated values, profile changes need the owner's session, and passwords are redacted in logs.
Model missing: rules alone.

## Latency (1,000 requests per case, localhost, one client at a time)
| Endpoint | Median off | Median on | Median added (paired) |
|---|---|---|---|
| /login | 13.0 ms | 13.7 ms | 0.9 ms |
| /search | 13.4 ms | 13.6 ms | 1.0 ms |
| /profile/update | 12.1 ms | 14.3 ms | 0.9 ms |
| /products/filter | 3.6 ms | 5.0 ms | 1.0 ms |

Detector alone: median 0.15 ms, p95 0.48 ms. Baselines vary between runs; compare the paired figure.

## Held-out test rows through the app (seed 42)
| Rows | Blocked (403) | Wrong shape (400) | Allowed |
|---|---|---|---|
| Original malicious (44) | 41 | 3 | 0 |
| Original benign (32) | 13 | 6 | 13 |
| Synthetic benign (225) | 0 | 0 | 225 |

Over 5 seeds: recall 1.00, false-positive rate 0.088, and 0.63 on original benign rows. The rules were
written after seeing the data, so the recall is optimistic.

## The model adds nothing here
"Rules alone" and "rules or model" give identical figures on every test split. The model is kept as a
second check for inputs unlike these, which is untested.

An earlier policy (model plus only the high-precision rules) had fewer false alarms (FPR 0.049) but let
10 of 44 original attacks through. Augmenting the model was also tried; the augmented version refuses
`{"filters": {"age": {"$gt": 20}}}`, so it is not deployed.

## Limits
- Werkzeug development server, one client; no load or concurrency test.
- Login has no rate limit; search is open; the dashboard and its logs have no authentication.
- MongoDB runs without authentication, on localhost.

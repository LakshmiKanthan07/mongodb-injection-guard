# mongoguard: blocking MongoDB operator injection

A request such as `{"username": "admin", "password": {"$ne": null}}` can turn a login query into
"any password". mongoguard checks each request against a schema for its endpoint and refuses
operators, types and fields that the endpoint does not allow, before your handler runs.

Built as a Big Data Analytics capstone (22AIE312) by Kavya SV and Lakshmi Kanthan S. It comes with a
demo application and dashboard, a machine learning study and a PySpark log-processing pipeline.

![Detection log in the dashboard](docs/screenshots/logs.png)

## Use it in a Flask app
```powershell
pip install .
```
```python
from flask import Flask, g
from mongoguard.flask import MongoGuard

ENDPOINTS = {
    "/books": {
        "methods": ("POST",),
        "fields": {"title": "string",
                   "year": {"keys": (), "operators": ("$gt", "$gte", "$lt", "$lte")}},
    },
}
app = Flask(__name__)
MongoGuard(ENDPOINTS).init_app(app)

@app.post("/books")
def books():
    return {"accepted": g.params}   # decoded and checked
```
`{"title": {"$ne": null}}` now gets 403, `{"author": "x"}` gets 400, and encoded operators are
decoded before inspection. A runnable version is in [examples/minimal_app.py](examples/minimal_app.py).

**What it does not do**
- It inspects only the paths in your schema.
- It does not catch filters that match everything, such as `{"$gte": 0}`, or expensive regular expressions.
- It does not replace building queries safely in your handlers, or authentication.

## Demo application
Needs Python 3.10+ and MongoDB on `127.0.0.1:27017`.
```powershell
python -m venv .venv
```
```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```
```powershell
.\.venv\Scripts\python.exe -m app.backend.app
```
Open `http://127.0.0.1:5000`. Demo users: `asha` / `demo-pass-1`, `ravi` / `demo-pass-2`.
Without a trained model (it is not in the repository) the app decides by rules alone.

## How well it works
Measured on this project's own test data. Request context and most normal traffic are synthetic, so
these are not real-world accuracy figures.

| Measure | Result |
|---|---|
| Attacks blocked (held-out test, 5 splits) | 100% |
| Normal requests wrongly blocked (5 splits) | 9% overall, 63% of the original dataset's normal rows |
| Median time added per request (local, one client) | about 1 ms |
| 500,000 log records through the PySpark pipeline | 28 to 46 s on one laptop, over three runs |

- The rules were written after seeing the data, so 100% is optimistic.
- The original rows are mostly database commands rather than web requests, hence the high figure there.
- An XGBoost model runs beside the rules. On this test data it blocks nothing the rules miss.
- Spark was no faster than plain pandas at this size.

The full study, including what did not work, is in [docs/report.md](docs/report.md).

## Test
```powershell
.\.venv\Scripts\python.exe -m pytest -q
```
Tests that need the dataset are skipped without it; app tests need MongoDB.

## Layout
| Folder | Content |
|---|---|
| `mongoguard/` | The reusable package: schema checks, rules, decoding, Flask integration |
| `app/` | Demo application and dashboard |
| `src/` | Dataset, models, experiments, Spark pipeline |
| `docs/` | [Report](docs/report.md), [architecture](docs/architecture.md), [method](docs/methodology.md), [reproduction](docs/reproduce.md), [demo script](docs/demo.md) |

## Data
The study uses the dataset of Rameshwar et al. (Data in Brief, 2024,
[doi:10.1016/j.dib.2024.110289](https://doi.org/10.1016/j.dib.2024.110289)). It is not redistributed
here. Place it at the path given in `src/config.py`.

The demo is for local use: MongoDB runs without authentication and the server listens only on localhost.

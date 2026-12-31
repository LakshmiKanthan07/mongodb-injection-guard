"""Read-only dashboard API and static files. Inspection here never touches the database with user input."""
import json
from pathlib import Path

import plotly
from flask import abort, jsonify, request, send_from_directory

from mongoguard.inspect import FORMAT_ONLY
from src import config
from src.features.extract import violations
from src.features.schemas import ENDPOINTS

FRONTEND = config.ROOT / "app/frontend"
PLOTLY = Path(plotly.__file__).parent / "package_data"
METRICS = ("detectors", "adversarial", "served_model", "latency", "spark", "text_baseline", "combined")


def register_dashboard(app, db, detector, read_params):
    @app.get("/")
    def index():
        return send_from_directory(FRONTEND, "index.html")

    @app.get("/assets/<path:name>")
    def assets(name):
        return send_from_directory(FRONTEND, name)

    @app.get("/vendor/plotly.min.js")
    def plotly_js():
        return send_from_directory(PLOTLY, "plotly.min.js")

    @app.get("/api/overview")
    def overview():
        counts = {row["_id"]: row["n"] for row in db.logs.aggregate([{"$group": {"_id": "$outcome", "n": {"$sum": 1}}}])}
        return jsonify(counts=counts, total=sum(counts.values()), model=detector.version,
                       model_loaded=detector.bundle is not None, database="connected")

    @app.get("/api/logs")
    def logs():
        rows = list(db.logs.find({}, {"_id": 0}).sort("time", -1).limit(100))
        for row in rows:
            row["time"] = row["time"].isoformat()
        return jsonify(rows)

    @app.get("/api/metrics/<name>")
    def metrics(name):
        if name not in METRICS:
            abort(404)
        path = config.ROOT / f"experiments/metrics/{name}.json"
        return jsonify(json.loads(path.read_text()) if path.exists() else None)

    @app.post("/api/context-demo")
    def context_demo():
        """One body judged at several endpoints. Nothing is queried or written."""
        params = read_params()
        out = []
        for endpoint, schema in ENDPOINTS.items():
            record = {"endpoint": endpoint, "method": "PUT" if "PUT" in schema["methods"] else "POST", "params": params}
            verdict = detector.decide(record)
            format_only = verdict["rules"] and set(verdict["rules"]) <= set(FORMAT_ONLY)
            out.append({"endpoint": endpoint, "method": record["method"],
                        "blocked": verdict["blocked"] and not format_only,
                        "score": verdict["score"], "reasons": verdict["reasons"],
                        "schema_errors": [reason for _, reason in violations(record)],
                        "schema": schema["fields"]})
        return jsonify(payload_bytes=len(request.get_data()), results=out)

    @app.after_request
    def security_headers(response):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
            "frame-ancestors 'none'; base-uri 'none'")
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

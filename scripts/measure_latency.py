"""Latency with the middleware off and on, over HTTP on localhost. Run: python -m scripts.measure_latency"""
import http.client
import json
import logging
import platform
import random
import threading
import time
from collections import Counter

import numpy as np
from pymongo import MongoClient
from werkzeug.serving import make_server

from app.backend.app import create_app
from mongoguard.inspect import FORMAT_ONLY
from src import config
from src.data.build import benign_params, build
from src.detection.detector import Detector
from src.features.schemas import ENDPOINTS

PER_ENDPOINT, WARMUP = 1000, 50


def sign_in(port) -> str:
    """Session cookie for the demo user with id 1000, needed for profile updates."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    conn.request("POST", "/login", json.dumps({"username": "asha", "password": "demo-pass-1"}),
                 {"Content-Type": "application/json"})
    cookie = conn.getresponse().getheader("Set-Cookie").split(";")[0]
    conn.close()
    return cookie


def send(port, method, path, params, cookie=""):
    start = time.perf_counter()
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    conn.request(method, path, json.dumps(params), {"Content-Type": "application/json", "Cookie": cookie})
    response = conn.getresponse()
    response.read()
    conn.close()
    return (time.perf_counter() - start) * 1000, response.status


def pct(values):
    return {"median_ms": round(float(np.median(values)), 3), "p95_ms": round(float(np.percentile(values, 95)), 3)}


if __name__ == "__main__":
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    client = MongoClient("127.0.0.1", 27017, serverSelectionTimeoutMS=3000)
    client.drop_database("bd44_latency")
    detector = Detector()
    servers = {name: make_server("127.0.0.1", 0, create_app(client.bd44_latency, detector, inspect=on), threaded=True)
               for name, on in (("off", False), ("on", True))}
    for server in servers.values():
        threading.Thread(target=server.serve_forever, daemon=True).start()

    cookies = {name: sign_in(server.server_port) for name, server in servers.items()}
    rng = random.Random(2026)  # not a seed used for training data
    attack = ("POST", "/login", {"username": "asha", "password": {"$ne": None}})
    report = {"model": detector.version, "requests_per_case": PER_ENDPOINT, "endpoints": {}}
    for endpoint, schema in ENDPOINTS.items():
        method = "PUT" if "PUT" in schema["methods"] else "POST"
        times, statuses = {"off": [], "on": []}, Counter()
        for i in range(WARMUP + PER_ENDPOINT):
            params = benign_params(endpoint, rng)
            if "user_id" in params:
                params["user_id"] = "1000"  # the signed-in user
            for name in rng.sample(["off", "on"], 2):  # interleaved, random order
                ms, status = send(servers[name].server_port, method, endpoint, params, cookies[name])
                if i >= WARMUP:
                    times[name].append(ms)
                    if name == "on":
                        statuses[status] += 1
        report["endpoints"][endpoint] = {
            "off": pct(times["off"]), "on": pct(times["on"]),
            "paired_overhead": pct(np.subtract(times["on"], times["off"])),
            "benign_statuses_with_middleware": dict(statuses)}

    blocked = [send(servers["on"].server_port, *attack) for _ in range(PER_ENDPOINT)]
    report["blocked_attack"] = {**pct([ms for ms, _ in blocked]), "statuses": dict(Counter(s for _, s in blocked))}

    decide = []
    for _ in range(PER_ENDPOINT):
        record = {"endpoint": "/search", "method": "POST", "params": benign_params("/search", rng)}
        start = time.perf_counter()
        detector.decide(record)
        decide.append((time.perf_counter() - start) * 1000)
    report["detector_only"] = pct(decide)

    # What each layer does with the held-out rows. The served model was trained with seed config.SEED.
    outcomes = Counter()
    for r in build():
        if r["split"] == "test":
            decision = detector.decide(r)
            format_only = decision["rules"] and set(decision["rules"]) <= set(FORMAT_ONLY)
            verdict = "allowed" if not decision["blocked"] else "400_schema" if format_only else "403_detector"
            outcomes[f"{r['source']}|{'malicious' if r['label'] else 'benign'}|{verdict}"] += 1
    report["held_out_test_rows"] = dict(sorted(outcomes.items()))
    report["machine"] = {"processor": platform.processor(), "python": platform.python_version(),
                         "server": "werkzeug threaded, one client, sequential requests"}

    for server in servers.values():
        server.shutdown()
    client.drop_database("bd44_latency")
    (config.ROOT / "experiments/metrics/latency.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=1))

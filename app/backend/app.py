"""Demo application protected by the detection middleware. Run: python -m app.backend.app

Request context comes from our own endpoint schemas; users and products are synthetic.
Profile changes need a signed-in session. Local demonstration only.
"""
import json
import logging
import re
import secrets
import time
from datetime import datetime, timezone

from flask import Flask, g, jsonify, session
from pymongo import MongoClient
from werkzeug.security import check_password_hash, generate_password_hash

from app.backend.dashboard import register_dashboard
from mongoguard.flask import BadRequest, MongoGuard, read_params
from src.detection.detector import Detector
from src.features.schemas import ENDPOINTS, RANGE

DEMO_USERS = [("asha", "Asha", "demo-pass-1"), ("ravi", "Ravi", "demo-pass-2")]


def redact(value, secret=False):
    if isinstance(value, dict):
        return {k: redact(v, secret or "pass" in k.lower() or "pwd" in k.lower()) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v, secret) for v in value]
    return "***" if secret else value


def scalar(value):
    if not isinstance(value, (str, int, float, bool)):
        raise BadRequest("filter values must be plain values")
    return value


def clause(value):
    """Rebuild an allowed filter from scratch; client objects never reach the database."""
    if not isinstance(value, dict):
        return scalar(value)
    out = {}
    for op, arg in value.items():
        if op in (*RANGE, "$eq"):
            out[op] = scalar(arg)
        elif op == "$in" and isinstance(arg, list) and len(arg) <= 20:
            out[op] = [scalar(a) for a in arg]
        elif op == "$regex" and isinstance(arg, str):
            out[op] = "^" + re.escape(arg.removeprefix("^")[:50])  # literal prefix only
        else:
            raise BadRequest("unsupported filter")
    return out


def seed_demo_data(db):
    if not db.users.count_documents({}):
        db.users.insert_many([{"user_id": str(1000 + i), "username": u, "name": n, "role": "member",
                               "status": "active", "age": 25 + i, "password_hash": generate_password_hash(p)}
                              for i, (u, n, p) in enumerate(DEMO_USERS)])
    if not db.products.count_documents({}):
        db.products.insert_many([{"name": n, "category": c, "price": p} for n, c, p in
                                 [("Notebook", "books", 5), ("Laptop", "electronics", 800), ("Kite", "toys", 12)]])


def create_app(db=None, detector=None, inspect=True):
    db = db if db is not None else MongoClient("127.0.0.1", 27017, serverSelectionTimeoutMS=3000).bd44_demo
    detector = detector or Detector()
    seed_demo_data(db)
    app = Flask(__name__)
    app.secret_key = secrets.token_bytes(32)  # sessions end when the server restarts
    app.config["SESSION_COOKIE_SAMESITE"] = "Strict"
    app.config["TRUSTED_HOSTS"] = ["127.0.0.1", "localhost"]  # blocks DNS rebinding

    def log(record, status, outcome, decision):
        db.logs.insert_one({
            "time": datetime.now(timezone.utc), "request_id": g.request_id, "endpoint": record["endpoint"],
            "method": record["method"], "params": json.dumps(redact(record["params"]))[:2000],
            "status": status, "outcome": outcome, "rules": decision.get("rules", []),
            "reasons": decision.get("reasons", []), "score": decision.get("score"),
            "model_version": detector.version, "latency_ms": (time.perf_counter() - g.start) * 1000})

    MongoGuard(ENDPOINTS, detector, on_decision=log, enabled=inspect).init_app(app)
    register_dashboard(app, db, detector, read_params)

    def text(field, required=True):
        value = g.params.get(field)
        if value is None and not required:
            return None
        if not isinstance(value, str) or len(value) > 200:
            raise BadRequest(f"'{field}' must be a short string")
        return value

    @app.post("/login")
    def login():
        user = db.users.find_one({"username": text("username")})
        if not user or not check_password_hash(user["password_hash"], text("password")):
            return jsonify(error="wrong username or password"), 401
        session.clear()
        session["user_id"] = user["user_id"]
        return jsonify(ok=True, name=user["name"], user_id=user["user_id"])

    @app.route("/search", methods=["GET", "POST"])
    def search():
        query, filters = {}, g.params.get("filters", {})
        if not isinstance(filters, dict):
            raise BadRequest("'filters' must be an object")
        for key, value in filters.items():
            if key not in ENDPOINTS["/search"]["fields"]["filters"]["keys"]:
                raise BadRequest("unsupported filter")
            query[key] = clause(value)
        if term := text("query", required=False):
            query["name"] = {"$regex": re.escape(term), "$options": "i"}
        rows = db.users.find(query, {"_id": 0, "username": 1, "name": 1}).limit(20).max_time_ms(1000)
        return jsonify(results=list(rows))

    @app.put("/profile/update")
    def update_profile():
        if "user_id" not in session:
            return jsonify(error="sign in first"), 401
        if text("user_id") != session["user_id"]:
            return jsonify(error="you can only change your own profile"), 403
        changes = {f: v for f in ("name", "email") if (v := text(f, required=False)) is not None}
        if not changes:
            raise BadRequest("nothing to update")
        result = db.users.update_one({"user_id": session["user_id"]}, {"$set": changes})
        return jsonify(updated=result.modified_count)

    @app.post("/products/filter")
    def filter_products():
        query = {"category": text("category")}
        if (price := g.params.get("price_range")) is not None:
            if not isinstance(price, dict) or not set(price) <= set(RANGE) or not all(
                    isinstance(v, (int, float)) for v in price.values()):
                raise BadRequest("'price_range' takes numeric $gt, $gte, $lt, $lte")
            query["price"] = price
        return jsonify(results=list(db.products.find(query, {"_id": 0}).limit(20).max_time_ms(1000)))

    return app


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    create_app().run("127.0.0.1", 5000, debug=False)

"""Flask integration: strict input reading, then inspection before any handler runs.

    guard = MongoGuard({"/login": {"methods": ("POST",), "fields": {"username": "string"}}})
    guard.init_app(app)
    ...
    value = flask.g.params["username"]   # inside a handler: the decoded, checked body

Only the paths listed in the schema are inspected. Keep using safe query construction in handlers.
"""
import json
import time
import uuid
from urllib.parse import parse_qsl

from flask import g, jsonify, request

from .canonical import canonicalise, nest
from .inspect import FORMAT_ONLY, check

MAX_BODY = 8 * 1024
MAX_DEPTH = 8


class BadRequest(Exception):
    pass


def _no_duplicates(pairs):
    if len({k for k, _ in pairs}) != len(pairs):
        raise BadRequest("duplicate key")
    return dict(pairs)


def _check(value, level=0):
    """Refuse what is too deep or cannot be stored: MongoDB takes 64-bit integers and valid UTF-8."""
    if level > MAX_DEPTH:
        raise BadRequest("nesting too deep")
    if isinstance(value, dict):
        for key, child in value.items():
            _check(key, level)
            _check(child, level + 1)
    elif isinstance(value, list):
        for child in value:
            _check(child, level + 1)
    elif isinstance(value, str) and any("\ud800" <= c <= "\udfff" for c in value):
        raise BadRequest("invalid characters")
    elif isinstance(value, int) and not -2**63 <= value < 2**63:
        raise BadRequest("number out of range")


def read_params() -> dict:
    """The request body (or query string for GET) as a dict, or BadRequest."""
    if request.method in ("GET", "HEAD"):
        if len(request.query_string) > MAX_BODY:
            raise BadRequest("bad query string")
        pairs = parse_qsl(request.query_string.decode("utf-8", "replace"), keep_blank_values=True)
        if len(pairs) > 50 or len({k for k, _ in pairs}) != len(pairs):
            raise BadRequest("bad query string")
        params = nest(pairs)
    else:
        if not request.is_json:
            raise BadRequest("JSON body required")
        try:
            params = json.loads(request.get_data(), object_pairs_hook=_no_duplicates)
        except (ValueError, RecursionError):
            raise BadRequest("invalid JSON") from None
        if not isinstance(params, dict):
            raise BadRequest("JSON object required")
    _check(params)
    return params


class Rules:
    """The default detector: block whatever any rule flags."""
    version = "rules-only"

    def __init__(self, endpoints):
        self.endpoints = endpoints

    def decide(self, record: dict) -> dict:
        hits = check(canonicalise(record), self.endpoints)
        return {"blocked": bool(hits), "rules": [r for r, _ in hits], "reasons": [t for _, t in hits],
                "score": None, "model_version": self.version}


class MongoGuard:
    def __init__(self, endpoints: dict, detector=None, on_decision=None, enabled=True):
        """on_decision(record, status, outcome, decision) is called once per inspected request."""
        self.endpoints = endpoints
        self.detector = detector or Rules(endpoints)
        self.on_decision = on_decision
        self.enabled = enabled

    def init_app(self, app):
        # Flask defines the key with None, so setdefault would leave bodies unlimited.
        app.config["MAX_CONTENT_LENGTH"] = app.config.get("MAX_CONTENT_LENGTH") or MAX_BODY
        app.register_error_handler(BadRequest, lambda error: self._refuse(400, str(error)))
        app.before_request(self._inspect)

    @staticmethod
    def _refuse(status, message):
        return jsonify(error=message, request_id=g.get("request_id")), status

    def _inspect(self):
        rule = self.endpoints.get(request.path)
        if rule is None:
            return None
        g.start, g.request_id = time.perf_counter(), uuid.uuid4().hex
        method = "GET" if request.method == "HEAD" else request.method
        if method not in rule["methods"]:
            return None  # Flask answers 405
        record = {"endpoint": request.path, "method": method, "params": read_params()}
        # Handlers see the same decoded values that were inspected.
        g.params = canonicalise(record)["params"]
        if not self.enabled:
            return None
        decision = self.detector.decide(record)
        status, outcome = 200, "allowed"
        if decision["blocked"]:
            format_only = decision["rules"] and set(decision["rules"]) <= set(FORMAT_ONLY)
            status, outcome = (400, "rejected_by_schema") if format_only else (403, "blocked_by_detector")
        if self.on_decision:
            self.on_decision(record, status, outcome, decision)
        if status == 400:
            return self._refuse(400, "request does not match the expected format")
        if status == 403:
            return self._refuse(403, "request blocked")
        return None

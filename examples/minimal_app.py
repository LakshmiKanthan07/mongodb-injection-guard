"""Protect your own Flask app. Run from the project folder: python -m examples.minimal_app"""
from flask import Flask, g, jsonify

from mongoguard.flask import MongoGuard

ENDPOINTS = {
    "/books": {
        "methods": ("POST",),
        "fields": {"title": "string", "year": {"keys": (), "operators": ("$gt", "$gte", "$lt", "$lte")}},
    },
}

app = Flask(__name__)
MongoGuard(ENDPOINTS).init_app(app)


@app.post("/books")
def books():
    return jsonify(accepted=g.params)


if __name__ == "__main__":
    app.run("127.0.0.1", 5001)

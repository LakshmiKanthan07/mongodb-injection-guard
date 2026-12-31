"""Endpoint schemas, shared by the data builder, rules, features and middleware.

A field is "string", or a dict of the operators allowed inside it ("object" fields).
"""
RANGE = ("$gt", "$gte", "$lt", "$lte")

ENDPOINTS = {
    "/login": {
        "methods": ("POST",),
        "fields": {"username": "string", "password": "string"},
    },
    "/search": {
        "methods": ("GET", "POST"),
        "fields": {
            "query": "string",
            "filters": {
                "keys": ("status", "role", "age", "category", "last_login"),
                "operators": RANGE + ("$eq", "$in", "$regex"),
            },
        },
    },
    "/profile/update": {
        "methods": ("PUT",),
        "fields": {"user_id": "string", "name": "string", "email": "string"},
    },
    "/products/filter": {
        "methods": ("POST",),
        "fields": {"category": "string", "price_range": {"keys": (), "operators": RANGE}},
    },
}

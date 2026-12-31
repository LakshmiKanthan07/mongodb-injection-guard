import pytest
from pymongo import MongoClient

from app.backend.app import create_app

client = MongoClient("127.0.0.1", 27017, serverSelectionTimeoutMS=2000)
try:
    client.admin.command("ping")
except Exception:  # noqa: BLE001
    pytest.skip("MongoDB is not running", allow_module_level=True)


@pytest.fixture(scope="module")
def web():
    client.drop_database("bd44_test_dash")
    yield create_app(db=client.bd44_test_dash).test_client()
    client.drop_database("bd44_test_dash")


def test_pages_and_security_headers(web):
    for path in ("/", "/assets/app.js", "/assets/style.css", "/vendor/plotly.min.js"):
        response = web.get(path)
        assert response.status_code == 200
        response.close()
    assert "default-src 'self'" in web.get("/api/overview").headers["Content-Security-Policy"]
    assert web.get("/assets/../backend/app.py").status_code == 404
    assert web.get("/api/metrics/nope").status_code == 404
    assert web.get("/api/overview", headers={"Host": "evil.example"}).status_code == 400


def test_logs_and_overview_reflect_real_requests(web):
    web.post("/login", json={"username": "x", "password": {"$ne": 1}})
    assert web.get("/api/overview").json["total"] == 1
    assert web.get("/api/logs").json[0]["outcome"] != "allowed"


def test_context_demo_changes_verdict_with_endpoint_and_writes_nothing(web):
    before = client.bd44_test_dash.logs.count_documents({})
    results = {r["endpoint"]: r for r in web.post("/api/context-demo", json={"filters": {"age": {"$gt": 20}}}).json["results"]}
    search, login = results["/search"], results["/login"]
    assert not search["blocked"] and not search["schema_errors"]
    assert login["blocked"] or login["schema_errors"]
    assert client.bd44_test_dash.logs.count_documents({}) == before
    assert web.post("/api/context-demo", data="{", content_type="application/json").status_code == 400

"""Runs against the local MongoDB, in a throwaway database."""
import pytest
from pymongo import MongoClient

from app.backend.app import create_app
from src.detection.detector import Detector
from mongoguard.canonical import canonical_value

client = MongoClient("127.0.0.1", 27017, serverSelectionTimeoutMS=2000)
try:
    client.admin.command("ping")
except Exception:  # noqa: BLE001 - any failure means there is no server to test against
    pytest.skip("MongoDB is not running", allow_module_level=True)

LOGIN = {"username": "asha", "password": "demo-pass-1"}


@pytest.fixture(scope="module")
def db():
    client.drop_database("bd44_test")
    yield client.bd44_test
    client.drop_database("bd44_test")


@pytest.fixture(scope="module")
def web(db):
    return create_app(db=db).test_client()


@pytest.mark.parametrize("method,path,body", [
    ("post", "/login", LOGIN),
    ("post", "/search", {"filters": {"age": {"$gt": 20}}}),
    ("put", "/profile/update", {"user_id": "1001", "name": "Ravi K"}),
    ("post", "/products/filter", {"category": "books", "price_range": {"$lte": 10}}),
])
def test_legitimate_requests_pass(web, method, path, body):
    if path == "/profile/update":
        web.post("/login", json={"username": "ravi", "password": "demo-pass-2"})
    assert getattr(web, method)(path, json=body).status_code == 200


@pytest.mark.parametrize("method,path,body", [
    ("post", "/login", {"username": "asha", "password": {"$ne": None}}),
    ("post", "/login", {"username": {"$regex": ".*"}, "password": {"$gt": ""}}),
    ("post", "/search", {"filters": {"$where": "sleep(5000)"}}),
    ("put", "/profile/update", {"user_id": {"$ne": ""}, "name": "x"}),
    ("post", "/products/filter", {"category": {"$ne": None}}),
])
def test_attacks_never_reach_a_handler(web, method, path, body):
    assert getattr(web, method)(path, json=body).status_code in (400, 403)


def test_encoded_and_bracket_attacks_are_stopped(web):
    body = {"username": "asha", "password": "password%5B%24ne%5D=1"}
    assert web.post("/login", json=body).status_code == 403
    assert web.get("/search?filters[role][$ne]=x").status_code in (400, 403)
    assert web.get("/search?filters[age][$gte]=20").status_code == 200


def test_malformed_input_is_refused(web):
    send = lambda data, kind="application/json": web.post("/login", data=data, content_type=kind).status_code
    assert send("{") == 400
    assert send("[1]") == 400
    assert send('{"username":"a","username":"b"}') == 400
    assert send('{"a":' * 50 + "1" + "}" * 50) == 400
    assert send("username=a", "application/x-www-form-urlencoded") == 400
    assert send('{"username":"' + "a" * 10000 + '"}') == 413


def test_logs_redact_passwords_and_explain_blocks(web, db):
    web.post("/login", json={"username": "asha", "password": {"$ne": "hunter2"}})
    assert not db.logs.count_documents({"params": {"$regex": "hunter2|demo-pass"}})
    assert db.logs.find_one({"status": {"$in": [400, 403]}, "reasons": {"$ne": []}})


def test_without_a_model_the_rules_still_block(db, tmp_path):
    web = create_app(db=db, detector=Detector(tmp_path / "missing.joblib")).test_client()
    assert web.post("/login", json={"username": "a", "password": {"$ne": 1}}).status_code == 403
    assert web.post("/login", json=LOGIN).status_code == 200


def test_decoding_never_drops_a_parameter():
    assert len(canonical_value({"password": {"$ne": 1}, "pass%77ord": "a"})) == 2


@pytest.mark.parametrize("body", ['{"filters":{"\\ud800":1}}', '{"query":"\\ud800"}',
                                  '{"filters":{"age":{"$gt":1' + "0" * 40 + "}}}"])
def test_values_the_database_cannot_hold_are_refused_cleanly(web, body):
    assert web.post("/search", data=body, content_type="application/json").status_code == 400


def test_profile_changes_need_the_owner_signed_in(db):
    web = create_app(db=db).test_client()
    body = {"user_id": "1001", "name": "Mallory"}
    assert web.put("/profile/update", json=body).status_code == 401
    web.post("/login", json=LOGIN)  # asha is 1000
    assert web.put("/profile/update", json=body).status_code == 403
    assert not db.users.count_documents({"name": "Mallory"})
    assert web.put("/profile/update", json={"user_id": "1000", "name": "Asha K"}).status_code == 200


def test_anything_a_rule_flags_is_blocked(web):
    assert web.post("/search", json={"query": "';it=new Date();do{pt=new Date();}while(pt-it<5000);"}).status_code == 403

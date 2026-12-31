from src.detection.rules import check
from src.features.extract import extract


def request(endpoint, params, method="POST"):
    return {"endpoint": endpoint, "method": method, "params": params}


LOGIN = request("/login", {"username": "a", "password": {"$gt": ""}})
SEARCH = request("/search", {"filters": {"age": {"$gt": 20}}})


def test_same_operator_depends_on_context():
    assert check(LOGIN, context=True) and not check(SEARCH, context=True)
    assert check(LOGIN, context=False) and check(SEARCH, context=False)


def test_payload_features_ignore_context():
    moved = {**LOGIN, "endpoint": "/search", "method": "GET"}
    assert extract(LOGIN, False) == extract(moved, False)
    assert extract(LOGIN, True) != extract(moved, True)


def test_ordinary_words_are_not_flagged():
    for text in ("where to buy", "$5 deals", "o'brien", "in or out"):
        assert not check(request("/search", {"query": text}), context=False)


def test_script_in_allowed_string_field_is_flagged():
    assert check(request("/search", {"query": "';sleep(5000);"}), context=True)


def test_hostile_shapes_do_not_crash():
    for params in ({"x": [[{"$where": 1}]]}, {"filters": "text"}, {}):
        extract(request("/search", params), True)

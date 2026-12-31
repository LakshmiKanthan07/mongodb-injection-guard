"""The package on a schema of its own, with no model and no database."""
import pytest

from examples.minimal_app import app

web = app.test_client()


@pytest.mark.parametrize("body,status", [
    ({"title": "Dune", "year": {"$gte": 1960}}, 200),
    ({"title": {"$ne": None}}, 403),
    ({"year": {"$where": "sleep(1)"}}, 403),
    ({"title": "x' || '1'=='1"}, 403),
    ({"title": "a%5B%24ne%5D=1"}, 403),
    ({"author": "x"}, 400),
    ({"title": 7}, 400),
])
def test_guard(body, status):
    assert web.post("/books", json=body).status_code == status


def test_unreadable_input():
    assert web.post("/books", data="{", content_type="application/json").status_code == 400
    assert web.post("/books", data="title=x").status_code == 400


def test_oversized_body_is_refused():
    assert web.post("/books", json={"title": "a" * 10000}).status_code == 413

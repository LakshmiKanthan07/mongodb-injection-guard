import inspect
from collections import defaultdict

from src.data.build import build, enrich, stats
from src.data.parse import MARKERS, mask_markers, parse_payload

RECORDS = build()


def test_parser_never_needs_eval():
    assert parse_payload('{"a": {"$ne": 1}}') == ({"a": {"$ne": 1}}, "json")
    assert parse_payload('db.users.find({"age": {"$gt": 2}})') == ({"age": {"$gt": 2}}, "shell")
    for text in ("';sleep(5000);", "db.users.find().sort({})", '__import__("os")', "[1, 2]", "{" * 100000):
        assert parse_payload(text) == (text, "text")


def test_original_rows_and_labels_survive():
    original = [r for r in RECORDS if r["source"] == "original"]
    assert len(original) == 400 and sum(r["label"] for r in original) == 221


def test_no_family_or_shape_crosses_splits():
    splits = defaultdict(set)
    for r in RECORDS:
        splits[r["family_id"]].add(r["split"])
    assert all(len(s) == 1 for s in splits.values())


def test_every_split_has_both_labels():
    assert len({(r["split"], r["label"]) for r in RECORDS}) == 6


def test_markers_are_masked():
    assert not MARKERS.search(mask_markers("maliciouspassword Benign34 hacker"))
    assert not any(MARKERS.search(str(r["params"])) for r in RECORDS)


def test_context_cannot_see_or_predict_the_label():
    assert "label" not in inspect.signature(enrich).parameters
    s = stats(RECORDS)
    assert s["context_only_accuracy"] - s["majority_accuracy"] < 0.02


def test_same_seed_same_data():
    assert build() == RECORDS
    assert build(seed=7) != RECORDS


def test_benign_search_covers_every_optional_combination():
    shapes = {tuple(sorted(r["params"])) for r in RECORDS
              if r["source"] == "synthetic_benign" and r["endpoint"] == "/search"}
    assert shapes == {("query",), ("filters",), ("filters", "query")}

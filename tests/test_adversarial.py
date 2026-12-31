from src.adversarial.variants import conforming_attacks, has_signal, make_combinations, make_variants
from src.data.build import build
from mongoguard.canonical import canonical_value
from src.features.extract import violations

RECORDS = build()
VARIANTS = make_variants(RECORDS, 42)


def test_variants_stay_with_their_parent_family_and_split():
    home = {r["family_id"]: r["split"] for r in RECORDS}
    assert all(v["split"] == home[v["family_id"]] for v in VARIANTS if v["mutation"] != "schema_conforming")


def test_malicious_variants_keep_a_signal_and_parents_are_untouched():
    assert all(has_signal(v) for v in VARIANTS if v["label"] and v["mutation"] != "schema_conforming")
    assert build() == RECORDS
    assert any(not v["label"] for v in VARIANTS)


def test_conforming_attacks_pass_the_schema_and_test_templates_are_unseen():
    rows = conforming_attacks(42)
    assert not any(violations(r) for r in rows)
    split = lambda s: {r["template"] for r in rows if r["split"] == s}
    assert split("train") and split("test") and not split("train") & split("test")


def test_combinations_come_from_test_rows_only():
    combos = make_combinations(RECORDS, 42)
    assert combos and all(v["split"] == "test" and "+" in v["mutation"] for v in combos)


def test_canonicalisation_decodes_without_crashing():
    assert canonical_value("password[$ne]=1") == {"password": {"$ne": "1"}}
    assert canonical_value("%2524ne") == "$ne"
    assert canonical_value("\\u0024gt") == "$gt"
    for text in ("100% sure", "a[=", "x" + "[a]" * 500 + "=1", "a[b]=1&a[b][c]=2"):
        canonical_value(text)

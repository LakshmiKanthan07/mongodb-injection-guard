# Original dataset: first inspection (2026-12-29)

`finaldataset.json`: a JSON list of `{text, label}`; label is an integer, 1 = malicious.

| Measure | Value |
|---|---|
| Rows / malicious / benign | 400 / 221 / 179 |
| Unique texts (exact) | 303 |
| Texts with both labels (ignoring whitespace) | 7 |
| Structures after masking string values | 294 |
| Structures carrying both labels | 8 (22 rows) |
| `text` parses as JSON | 254 (139 malicious, 115 benign) |

## Findings that change the plan
1. **Label leakage in the values.** "malicious" appears in 33 malicious rows, "benign" in 36 benign
   rows. Some pairs differ only by that word. Any model that reads string values can cheat.
   Control: mask these marker words (and "hacker", 15 malicious / 2 benign) before any
   value-derived feature, and report results with and without masking.
2. **Contradictory labels.** Identical or same-structure inputs carry both labels, which caps what a
   structure-only model can score. Keep them, group each into one family, and report them.
3. **About a third of rows are not strict JSON** (146 of 400): application code such as
   `req.query.user`, and `db.` shell commands. The parser must handle or explicitly count these.
4. **Duplicates:** deduplicate by family before splitting.

Still to do: missing values, operator frequency table, depth distribution.

## Processed dataset (`python -m src.data.build`)
1,505 rows in 356 families: 400 original (221 malicious, 179 benign) and 1,105 synthetic benign.
Split 60/20/20 by family; the test set has 44 malicious and 257 benign (32 of them original). Benign `/search` requests carry
`query`, `filters` or both (generator `benign_v2`; earlier versions always sent `query`).
Seven tests pass, including no family crossing splits and identical output for the same seed.

**Method.** `parse_payload` keeps each row as a JSON object or a raw string, without evaluating it.
`enrich` assigns context from the payload alone. Dicts whose fields match an endpoint go there,
other dicts become `/search` filters, strings get a hashed endpoint and string field.
Synthetic benign rows copy the malicious rows' endpoint/method mix, so endpoint and method alone
score 0.8532, the same as always guessing benign. Families join identical request shapes and
original texts with 3-gram Jaccard of at least 0.8.

## Limits that affect the research questions
| Source, label | Follows schema | Breaks schema |
|---|---|---|
| original benign | 80 | 99 |
| original malicious | 95 | 126 |
| synthetic benign | 1,105 | 0 |

1. **On original rows, schema conformance barely relates to the label.** These rows are database
   commands and fragments, not HTTP requests. Context should not be expected to help much there.
2. **Any context gain will come largely from the synthetic rows**, which we wrote to fit the schemas.
   Report every metric for original and synthetic rows separately.
3. Synthetic rows are all benign, so "looks synthetic" also means benign.
4. No synthetic hard positives yet (schema-conforming attacks); they come with the adversarial step.
5. Masking removes the marker words only. Other value differences (`password123` vs `userpassword`)
   remain, so features must not use raw string content.
6. Benign families are few and large (largest 159 rows), so row counts overstate variety.

# Robustness results (E7, E8), 2026-12-29

Run: `python -m src.evaluation.run_adversarial`. Full numbers: `experiments/metrics/adversarial.json`.
Mean recall over 5 seeds. Variants are offline text for this project's own detectors.

## Method
Variants keep their parent's family and split. "Parent" is recall on the unmutated rows the variants
came from. "Held out" augments with every family except the one tested. Combinations (two mutations)
are never trained on. Schema-conforming attacks use templates unseen in training.
Thresholds are chosen on clean validation data.

## XGBoost with context
| Variant family | Parent | No augmentation | Augmented, family seen | Augmented, family held out |
|---|---|---|---|---|
| Operator substitution | 0.87 | 0.79 | 0.94 | 0.51 |
| Combination ($or/$and) | 0.86 | 0.85 | 0.91 | 0.90 |
| Extra nesting | 0.86 | 0.86 | 0.98 | 0.98 |
| Encoding | 0.81 | 0.67 | 0.85 | **0.40** |
| Script rewriting | 0.87 | 0.76 | 0.77 | 0.71 |
| Schema-conforming | - | 0.70 | 0.70 | 0.70 |
| Two-mutation combinations | 0.89 | 0.79 | 0.96 | - |

Clean F1 0.75 without augmentation and 0.74 with it.

## Answer to RQ2
- **Drop from parent:** largest for encoding (-0.14), then script rewriting (-0.11) and two-mutation
  combinations (-0.10). Wrapping and nesting barely drop.
- **Recovery on families seen in training** is large for substitution, nesting, encoding and combinations.
- **On a held-out family** augmentation helps nesting and wrapping, does nothing for schema-conforming
  attacks, and makes substitution and encoding much worse.
- **Canonicalisation** (decoding first, no augmentation) takes rules from 0.63 to 1.00 on encoded
  variants and their false alarms on benign variants from 0.24 to 0.04. For XGBoost with context,
  encoding recall goes from 0.67 to 0.76.

## Attacks nothing catches
Catch-all filters on age, price, role and status, and a catastrophic regex, scored 0.00 for the hybrid
with and without augmentation. They look like legitimate searches and need value limits in the schema.

## Threats to validity
- The same author wrote the rules, variants and decoder, so all three fit each other.
- Schemas permit no benign form of wrapping or nesting, so a model can learn "wrapped = malicious".
- Small test sets per seed (about 8 combinations, 14-41 per family); several templates were tested
  in only one to four seeds.
- Payload-only XGBoost and the hybrid are in the JSON file.

# Methodology

## Problem
A request is `(endpoint, method, body)`. Learn whether it is benign or a MongoDB injection, and
measure what request context adds over the body alone.

## Data
400 original commands (221 malicious, 179 benign) plus 1,105 seeded benign requests. Details and
limits: [dataset_analysis.md](dataset_analysis.md). Context is synthetic and assigned without the label.

## Features
- **Structure:** count of each query operator, server-side JavaScript operators, depth, objects, arrays,
  key-value pairs, string length, punctuation, script tokens, operator text in strings, encoding marks.
- **Context:** endpoint, method, type mismatches, operators and keys the field does not permit,
  unknown parameters.

No raw words are used, because the original file leaks labels through words such as "malicious".

## Detectors
Rules (payload and context), Random Forest, XGBoost, and a hybrid. The hybrid strategy (OR,
high-precision rules then model, or stacked logistic regression) is chosen on validation.

## Protocol
- Splits 60/20/20 by family. Hyperparameters by grouped cross-validation on the training split.
- Thresholds: best validation F1 with false-positive rate at most 5%.
- 5 seeds, each rebuilding context assignment, benign traffic and splits.
- Context gain tested with a 95% bootstrap interval over test families.
- Robustness: leave one variant family out; combinations never trained on.

## What is ours and what is not
The dataset is from Rameshwar et al. (2024). Random Forest, XGBoost, stacking and schema validation
are standard methods. Ours is the synthetic context protocol, the MongoDB feature and variant set,
and the measured comparison. No claim of a new algorithm.

## Limits
Synthetic context and benign traffic; one laptop; the same author wrote rules, variants and decoder;
figures quoted in the literature survey, except those from [4], have not been checked against the publications.

## Deployed policy
The application blocks on any context rule, or on the model. This was chosen after seeing that the
validation-selected hybrid let attacks through that the rules flag, so it is an engineering choice and
not one of the pre-planned experiments.

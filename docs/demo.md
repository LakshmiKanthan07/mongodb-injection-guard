# Demonstration script (about 6 minutes)

Before: MongoDB running, model trained, app started, browser at `http://127.0.0.1:5000`.

1. **Overview.** State the question and that context and benign traffic are synthetic.
2. **Live detection.** `/login`: Normal sign-in (passes), then `$ne bypass` (refused, with reasons),
   then `Encoded bypass` (refused because input is decoded first).
3. **Same input, different verdict.** Keep `{"filters": {"age": {"$gt": 20}}}` and compare:
   allowed on `/search`, refused on the other endpoints. This is the core idea.
   On `/profile/update`, run Normal sign-in first, then show that changing another user is refused.
4. **Model performance.** Show payload against context, then the text-baseline table and say plainly that
   the context effect is unstable: it depends on the synthetic traffic. Then point at the orange bars: on the
   original dataset rows the false-positive rate stays high. Say why (they are database commands).
5. **Adversarial robustness.** Augmentation helps on families it has seen; held-out encoding gets worse.
6. **Big data.** Show time against size. pandas is faster up to 250,000 records and Spark only catches up at
   500,000. Times vary between runs. It is one laptop, not a cluster.
7. **Detection logs.** The requests from step 2, with passwords hidden.

## Questions to expect
- *Is the context real?* No. We defined the endpoint schemas and assigned them without using labels.
- *Why not only validate the schema?* The schema catches wrong shapes. Script inside an allowed string
  needs rules. The app blocks anything a rule flags; the model adds nothing on our test data.
- *Is the zero false-positive rate real?* Only on synthetic traffic from our own generator.

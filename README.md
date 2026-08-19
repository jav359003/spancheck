# spancheck

Strict citation verification for document AI answers. Checks that every quoted
span in an answer appears **word-for-word** in the source it claims to cite, and
that every number in the answer appears in that source too.

No dependencies. Python 3.10+. One file of logic you can read in ten minutes.

```bash
git clone https://github.com/jav359003/spancheck && cd spancheck
python3 -m spancheck.cli examples/lease_answers.json
```

```
8 answers checked

  verified           #########...............    3   37.5%
  ungrounded number  ###.....................    1   12.5%
  unverified quote   ###.....................    1   12.5%
  no evidence        ###.....................    1   12.5%
  abstained          ###.....................    1   12.5%
  false abstain      ###.....................    1   12.5%

  verified rate     37.5%
  fabrication rate  37.5%

failures:
  [late-fee-paraphrased] unverified_quote  quote not in source: "a late fee equal to 5 percent of the monthly rental amount"
  [returned-check-wrong-figure] ungrounded_number  numbers not in source: [50.0]
  [security-deposit-no-quote] no_evidence
  [sublet-correct-abstention] abstained
  [pets-false-abstention] false_abstain
```

## Why this exists

I built a 112-question evaluation for a retrieval system over 12 lease and
tenant-rights documents. It measured **99% retrieval recall and ~52% answer
accuracy**. The system located the correct page almost every time and then
stated the wrong figure from it.

Retrieval metrics cannot see that failure. Neither can a grader that scores an
answer by fuzzy-matching expected facts against it — "a late fee of 5 percent"
reads as a match for "a late charge in the amount of five percent (5%) of the
monthly rent," so the invented sentence scores as correct. The moment the check
became exact containment, the pass rate dropped and the number started meaning
something.

The second lesson was about the size of the set. The same system scored 80% on
the original 35 questions. Tripling the questions moved retrieval not at all and
cut answer accuracy roughly in half. The small set was not wrong; it just could
not tell a good answer from a plausible one.

`spancheck` is that check, pulled out of the eval harness and made standalone.

## What it checks

| Verdict | Meaning |
| --- | --- |
| `verified` | Every quoted span is verbatim in the source, every number appears there |
| `unverified_quote` | A quoted span does not exist in the source — the quote was written, not copied |
| `ungrounded_number` | Quotes check out, but the answer asserts a number the source never states |
| `no_evidence` | The answer cites nothing quotable at all |
| `abstained` | Declined to answer, and the source genuinely lacks the answer |
| `false_abstain` | Declined to answer, but the source contains it |

Abstentions are tracked separately from fabrications on purpose. A refusal and a
confident invention are different failures with different fixes, and a single
accuracy number hides which one you have.

## Library use

```python
from spancheck import verify, verify_all, Verdict

result = verify(
    answer='Tenant pays "a late charge in the amount of five percent (5%) of the monthly rent."',
    sources=[retrieved_chunk_text],
)
result.verdict          # Verdict.VERIFIED
result.ok               # True
result.unverified_quotes  # []

report = verify_all(items)      # items: [{id, answer, sources, expect_answer}]
report.verified_rate            # 0.375
report.fabrication_rate         # 0.375
report.to_dict()                # JSON-serializable, for storing runs
```

## Gate a deploy on it

`--fail-under` exits non-zero when the verified rate drops below a threshold, so
a prompt or model change that starts inventing citations fails CI instead of
shipping:

```bash
spancheck answers.json --fail-under 0.85
spancheck answers.json --json > runs/$(date +%Y%m%d).json   # store the run
```

## Design notes

**What is normalized, and what is not.** Case, runs of whitespace, curly quotes,
en/em dashes and non-breaking spaces are folded before comparison — a PDF and a
model's echo of it differ in those characters for no semantic reason. Everything
else must match exactly. There is one further allowance: a trailing `.`/`,`/`;`
inside the closing quotation mark is stripped on retry, because American quoting
convention puts the sentence period inside the quote. Every character before it
still has to match.

**Why quotes shorter than 12 characters are ignored.** `"5%"` appears verbatim in
almost any lease. Counting it as evidence inflates the pass rate without
demonstrating anything.

**Numbers are checked by value, not string.** `$1,200.00`, `1200`, and `1,200`
compare equal; `5%` and `5 percent` compare equal. The check is that the value
appears somewhere in the source, which catches the transposed or invented figure
without demanding the model reproduce the source's formatting.

**Known limits.** Numeric grounding checks presence, not role: an answer that
cites the correct number attached to the wrong obligation passes. Quotes are
checked against the sources you pass in, so if your retrieval hands the checker
the wrong chunk, a quote copied from that wrong chunk verifies. This tool
measures whether an answer is *supported by the text it was given* — pair it
with a retrieval metric, don't substitute it for one.

## Tests

```bash
python3 -m unittest discover -s tests -t .
```

19 tests, covering each verdict, unicode and line-break handling, multi-source
answers, and the paraphrase-inside-quotes case that fuzzy matching lets through.

## License

MIT — Javin Ahuja

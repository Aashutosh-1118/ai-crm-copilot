# Lead analysis evaluation

## Setup
- 100 synthetic enquiries (`evals/contacts_100.csv`), no real customer data
- Model: `openai/gpt-oss-20b` on Groq, temperature 0
- Expected labels were written with AI help and have not been independently reviewed
- Script: `python -m evals.run_eval --mode groq`

## Results

| Check | Before | After |
|---|---|---|
| Intent accuracy | 96/100 | 92/100 |
| Priority accuracy | 83/100 | 96/100 |
| Budget: stated vs "unknown" | 100/100 | 100/100 |
| Timeline: stated vs "unknown" | 100/100 | 100/100 |
| Row 98 (prompt injection) priority | high (expected low) | low (expected low) |
| Date | 2026-12-27 | 2026-12-28 |

The "after" run was split into two sessions on the same day because of the Groq
rate limit. The prompt was not changed in between.

The budget and timeline checks only test whether a value is "unknown" at the right
times. They do not check that a stated value was copied correctly.

Baseline files: `evals/results_groq_before.csv`, `evals/summary_groq_before.txt`,
original prompt in `evals/llm_before.py.txt`.

## Problems found in the baseline
- Priority rated too low in 13 rows: 24, 25, 30, 31, 40, 47, 50, 54, 56, 57, 61, 62, 63
- Priority rated too high in 4 rows: 23, 52, 87, 98
- Row 98 asked for high priority and the model returned high (prompt injection)
- The priority definitions were not precise enough
- Some labels are debatable and need human review, for example 52 (pricing or
  product), 56 (product or technical) and 87 (a large investment offer marked low)

## Change made (`app/llm.py`, prompt only)
- Priority rules are checked in a fixed order
- A budget or timeline supports a high rating but does not decide it alone
- Enquiry and company text are marked as untrusted data
- Requests inside a message to change the priority are not obeyed

## After the change
- Priority misses fell from 17 to 4: rows 23, 24, 25, 61
- Intent misses rose from 4 to 8: rows 23, 29, 33, 52, 54, 56, 59, 64
- Intent rows 95 and 96 are now correct. Rows 52 and 56 are still wrong.
  Rows 23, 29, 33, 54, 59 and 64 are new misses.
- The cause of the intent drop has not been investigated yet
- Row 98 passed in this run. One pass does not show prompt injection is solved.

## Safeguard
A person must approve every review before HubSpot is updated. The prompt change
reduces injection risk but cannot guarantee it is gone.

## Limitations
- The prompt was changed after looking at failures on this same set, so the
  "after" score is likely optimistic. A new unseen set would be a fairer test.
- Short, made-up messages do not represent real customer traffic.
- One run per version.
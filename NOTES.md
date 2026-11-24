# Notes

## Decisions
Newest last.

### 2026-11-24
- Save a baseline snapshot instead of recomputing it on every run.
  Why: results stay deterministic over time. Proposed by: me.
- Also freeze the 40 packages' data and the reference date.
  Why: otherwise scores still change over time. Proposed by: me.
- `fetch` saves a dated snapshot and never overwrites an old one. `score` runs offline from a chosen snapshot.
- Target is Python 3.12 on Linux; x86_64 and glibc are assumed. The local machine's environment is never used.
- Dependencies whose markers do not match the target, and optional extras, are skipped.
- `requirements.txt` is copied verbatim from the assignment. It is input data and is never installed.
- No scheduler. Monthly refresh is only mentioned in the README.

## Open questions
- Which version of each package is assessed: the latest, or the lowest the specifier allows?
- Which snapshot data is committed, so that reviewers can run `score` offline?
- Does the tool use third-party libraries or only the standard library?
- Risk signals, weights, and handling of missing data.

## AI mistakes caught
Only real ones, added when they happen. None so far.

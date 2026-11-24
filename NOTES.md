# Notes

## Decisions
Newest last.

### 2026-11-24
- Save a baseline snapshot instead of recomputing it on every run.
  Why: results stay deterministic over time. Proposed by: me.
- Also freeze the 40 packages' data and the reference date.
  Why: otherwise scores still change over time. Proposed by: AI, approved by me.
- `fetch` saves a dated snapshot and never overwrites an old one. `score` runs offline from a chosen snapshot.
  Why: old scores stay reproducible. Proposed by: AI, approved by me.
- The model accounts for the target, Python 3.12 on Linux.
  Why: the assignment specifies it. Raised by: me.
- Assume x86_64 and glibc, and ignore the local machine's environment.
  Why: the assignment does not specify architecture or libc, and my machine runs Windows.
  Proposed by: AI, approved by me.
- Skip dependencies whose markers do not match the target, and optional extras.
  Why: pip would not install them on our target. Proposed by: AI, approved by me.
- Copy `requirements.txt` verbatim from the assignment and never install it.
  Why: it is the input, not the tool's dependencies. Proposed by: AI, approved by me.
- Refresh the data periodically (weekly or monthly). Proposed by: me.
- Refresh monthly, with no scheduler; only mentioned in the README.
  Why: the baseline changes slowly and the assignment does not ask for a scheduler.
  Proposed by: AI, approved by me.

## Open questions
- Which version of each package is assessed: the latest, or the lowest the specifier allows?
- Which snapshot data is committed, so that reviewers can run `score` offline?
- Does the tool use third-party libraries or only the standard library?
- Risk signals, weights, and handling of missing data.

## AI mistakes caught
Only real ones, added when they happen. None so far.

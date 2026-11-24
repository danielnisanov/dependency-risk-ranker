# Dependency Risk Ranker
Home assignment: rank the 40 packages in requirements.txt by risk.

## Assignment rules
- Package data: only https://pypi.org/pypi/<name>/json. No API key, no scraping.
- Baseline: first 5,000 packages from https://hugovk.github.io/top-pypi-packages/
- Scores are relative to the baseline. No hand-picked absolute thresholds.
- Deterministic (same input, same score) and explainable per package.
- Output: all 40 ranked, with score and driving signals. One concrete
  recommendation for each of the top 10: upgrade / pin / replace with X / do nothing.

## Target environment
- Python 3.12 on Linux. Never use the local machine's environment (Windows).
- Assumption: x86_64, glibc.
- Skip dependencies whose markers do not match the target, and optional extras.
- requirements.txt is input data. Do not install it.

## Decisions
- `fetch` downloads data and saves a dated snapshot. Never overwrite an old one.
- `score` runs offline from a chosen snapshot.
- The 40 packages and the baseline share one snapshot and one reference date.
- Never use today's date in scoring.
- No scheduler. Monthly refresh is only mentioned in the README.

## Working style
- I decide on the risk model. Suggest options and wait for my approval.
- Small steps. Stop after each one so I can review and commit.
- Write tests for scoring logic. Keep code and docs short and simple.
- Log decisions in NOTES.md. Never invent AI mistakes for HOW_I_BUILT_IT.md.
- Commit directly to main, only after my approval. No new branches. Push only when asked.
- In NOTES.md, record who proposed each decision. If unsure, ask me. Never guess.
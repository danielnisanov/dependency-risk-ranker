# Dependency Risk Ranker

Ranks the 40 packages in `requirements.txt` by risk, relative to the top 5,000 PyPI packages,
and recommends an action for the 10 riskiest.

**Status:** project skeleton. No code yet.

## Target environment
Python 3.12 on Linux (assumed x86_64, glibc).

`requirements.txt` is input data for the tool. **Do not install it.**

## Data sources
- Package metadata: `https://pypi.org/pypi/<name>/json`
- Baseline: first 5,000 packages from https://hugovk.github.io/top-pypi-packages/

## Planned workflow
1. `fetch` downloads the data and saves a dated snapshot. Existing snapshots are never overwritten.
2. `score` runs offline on a chosen snapshot. The 40 packages and the baseline share that snapshot
   and one reference date, so the same requirements.txt and snapshot always give the same scores.

There is no scheduler. To refresh, run `fetch` again, for example monthly.

## Sections to add
- How to run
- Risk model and assumptions
- How the baseline is used
- Results

Decisions are logged in [NOTES.md](NOTES.md).

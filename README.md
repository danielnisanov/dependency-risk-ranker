# Dependency Risk Ranker

Ranks the 40 packages in `requirements.txt` by risk, relative to the top 5,000 PyPI packages, and
recommends an action for the 10 riskiest.

**Status:** signal extraction is implemented. Fetching, scoring and recommendations are not.

## Assignment requirements
- Package data only from `https://pypi.org/pypi/<name>/json`. No API key, no scraping.
- Baseline: the first 5,000 packages of https://hugovk.github.io/top-pypi-packages/. Scores are relative
  to it, without hand-picked absolute thresholds.
- Deterministic (same input, same score) and explainable per package.
- Output: all 40 ranked, with a score and the signals behind it, and one concrete recommendation for each
  of the top 10 (upgrade, pin, replace with X, do nothing).
- The service runs on Python 3.12 on Linux. `requirements.txt` is input data. **Do not install it.**

## Workflow
1. `fetch` (planned) downloads the data and saves a dated snapshot. Existing snapshots are never overwritten.
2. `score` (planned) runs offline on a chosen snapshot. The same `requirements.txt`, snapshot,
   configuration and model version always give the same result.

Refresh is manual, for example monthly. The target environment is defined in `config/target.json`.

## Setup and tests
Requires Python 3.11 or newer.

```
python -m venv .venv
.venv\Scripts\activate          # Linux or macOS: source .venv/bin/activate
python -m pip install -e ".[dev]"
python -m pytest
```

`packaging` is pinned because its version, specifier and wheel-tag rules affect the results. 24.2 is the
version the exploration spike used, so results can be compared with it.

## Documents
- [RISK_MODEL.md](RISK_MODEL.md): definitions, assumptions and limits of the model
- [NOTES.md](NOTES.md): decisions, open questions and AI use

# Dependency Risk Ranker

Ranks the 40 packages in `requirements.txt` by risk, relative to the top 5,000 PyPI packages, and
recommends an action for the 10 riskiest.

**Status:** fetching, snapshots and signal extraction are implemented. Scoring and recommendations are not.

## Assignment requirements
- Package data only from `https://pypi.org/pypi/<name>/json`. No API key, no scraping.
- Baseline: the first 5,000 packages of https://hugovk.github.io/top-pypi-packages/. Scores are relative
  to it, without hand-picked absolute thresholds.
- Deterministic (same input, same score) and explainable per package.
- Output: all 40 ranked, with a score and the signals behind it, and one concrete recommendation for each
  of the top 10 (upgrade, pin, replace with X, do nothing).
- The service runs on Python 3.12 on Linux. `requirements.txt` is input data. **Do not install it.**

## Workflow
1. `fetch` downloads the data and saves a dated snapshot. Existing snapshots are never overwritten.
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

## Fetching data
Run from the repository root.

```
python -m dependency_risk fetch                      # about 5,000 requests
python -m dependency_risk fetch --resume             # continue, or retry what failed
python -m dependency_risk fetch --restart            # delete the unfinished run, after confirmation
python -m dependency_risk fetch --finalize-partial   # save what was collected; requests nothing
python -m dependency_risk fetch --packages six,flask # trial run, kept in data/.cache/trials
```

| State | Meaning |
|---|---|
| `IN_PROGRESS` | Not every package was tried. Resume, or finalize explicitly. |
| `COMPLETE` | Every package was collected. The snapshot is saved automatically. |
| `PARTIAL` | Every package was tried and some failed. Resume, or finalize explicitly. |

- **Retries:** up to 5 attempts for network errors, unusable responses, HTTP 408, 425, 429 and 5xx. Other
  HTTP errors fail at once, and are tried once more on each resume. `Retry-After` pauses all workers; above 60
  seconds the collection stops. The latest wait of all workers is kept, and neither `--resume` nor
  `--restart` works before it.
- **Stopping:** Ctrl+C, or 20 consecutive failures. Each package counts once, in the order results arrive:
  after its last retry, or at once for a permanent error. A success or a "not found" (404, 410) resets the
  count. Downloads in flight are finished and kept.
- **Resume:** up to 24 hours after the start, with the same lists. Stored files are checked again, and damaged
  ones are downloaded again. After 24 hours the run can still be finalized.
- **Finalizing:** the stored files decide what was collected, not the recorded state. Damaged files are left
  out and reported. A snapshot is `COMPLETE` only if every package is there; otherwise it is `PARTIAL`, and lists
  failed packages and packages that were never attempted separately. If moving the raw data fails,
  `--finalize-partial` repeats only that.
- **Snapshot** (`data/prepared/snapshot/` when active; new ones wait in `data/.cache/staging/<id>/`): `manifest.json` (times, sources, coverage, failures, checksums),
  `baseline.json` (the ordered package list) and `packages.jsonl.gz` (selected fields exactly as PyPI returned
  them). Signals are computed from it when needed and are not stored.
- **Raw responses** stay in `data/.cache/raw/<id>/`, outside Git.

## Documents
- [RISK_MODEL.md](RISK_MODEL.md): definitions, assumptions and limits of the model
- [NOTES.md](NOTES.md): decisions, open questions and AI use

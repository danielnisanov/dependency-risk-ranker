# Dependency Risk Ranker

Ranks the 40 packages in `requirements.txt` by risk, relative to the top 5,000 PyPI packages, and
recommends an action for the 10 riskiest.

**Status:** fetching, snapshots, baseline signals, normalization, the Risk Score, recommendations and the
report (`score` command) are implemented.

## Assignment requirements
- Package data only from `https://pypi.org/pypi/<name>/json`. No API key, no scraping.
- Baseline: the first 5,000 packages of https://hugovk.github.io/top-pypi-packages/. Scores are relative
  to it, without hand-picked absolute thresholds.
- Deterministic (same input, same score) and explainable per package.
- Output: all 40 ranked, with a score and the signals behind it, and one concrete recommendation for each
  of the top 10 (upgrade, pin, replace with X, do nothing).
- The service runs on Python 3.12 on Linux. `requirements.txt` is input data. **Do not install it.**

## Workflow
The tool works on one active **Prepared Baseline** in `data/prepared/`: a snapshot of the PyPI metadata and
everything computed from it.

1. `fetch` downloads the data and saves a new snapshot in `data/.cache/staging/`. The active baseline is not
   changed. Replacing it as a whole, after validation, comes with the full refresh (planned).
2. `process` computes the signals of the active baseline's 5,000 packages and their statistics once and saves
   them. Offline.
3. Scoring (`scoring.assess_requirements`, for any requirements file) places each package against the saved
   statistics, computes its Risk Score and Treatment Priority, and ranks the packages. `score` adds the
   recommendations and writes the report. It runs offline. The same `requirements.txt`, baseline, configuration
   and model version always give the same result.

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
- **Snapshot** (`data/prepared/snapshot/` when active): `manifest.json` (times, sources, coverage, failures, checksums),
  `baseline.json` (the ordered package list) and `packages.jsonl.gz` (selected fields exactly as PyPI returned
  them). Signals are computed from it when needed and are not stored.
- **Raw responses** stay in `data/.cache/raw/<id>/`, outside Git.

## Processing
```
python -m dependency_risk process                # about one minute
```

Saves two files in `data/prepared/processed/`, neither of which depends on `requirements.txt`:

- `baseline_signals.json`: the signals of every baseline package. It records the snapshot, the target
  environment, a checksum of the extraction code and the `packaging` version.
- `statistics.json`: what normalization needs (sorted values, category counts), built from the saved signals
  without extracting them again. It records the checksum of those signals and the normalization method.

Each file is rebuilt only if it no longer fits; otherwise nothing is computed.

`process` also saves `recommendation_metadata.json.gz` (summary and description of every collected package,
11.7 MB compressed, 44.5 MB uncompressed). It is built from the local raw data of the same collection and
checked against the snapshot (provenance, checksum, exact package names, record structure and types). Without
raw data it is not rebuilt; a clean copy uses the committed file.

Recommendations follow RISK_MODEL.md section 13. They are Review whenever the metadata gives no reliable fix,
and they never edit the requirements file.

## Report
```
python -m dependency_risk score                                  # requirements.txt, about 13 seconds
python -m dependency_risk score --requirements other.txt --output data/results/other
```

The submitted results for `requirements.txt`: [report.md](data/results/report.md) and
[report.json](data/results/report.json).

One analysis is written in three forms:
- `data/results/report.md`: overview, ranking of every package with raw and normalized signals, the top 10
  recommendations with their evidence and alternatives, methodology and limits.
- `data/results/report.json`: the complete analysis with values as computed: target, snapshot, ranking,
  recommendations, alternatives and evidence. A missing value is `null`, never 0; `UNKNOWN` stays a status.
- The terminal: a short summary, critical findings, the top 10 and the paths of both files.

The report has no creation time, so the same inputs give the same bytes.

`run_info.json` next to it records when and how long the last computation took. It is shown only if it
belongs to the saved signals, and it never affects them.

## Data
| Path | Content | In Git |
|---|---|---|
| `data/prepared/snapshot/` | The active snapshot | Yes |
| `data/prepared/processed/` | Signals, statistics and run info of the active snapshot | Signals and statistics; not `run_info.json` |
| `data/results/` | `report.md` and `report.json` of `requirements.txt` | Yes, these two files only; other output is ignored |
| `data/.cache/` | Raw responses, open and staged runs, trials, research archive | No |

## Documents
- [RISK_MODEL.md](RISK_MODEL.md): definitions, assumptions and limits of the model
- [NOTES.md](NOTES.md): decisions, open questions and AI use

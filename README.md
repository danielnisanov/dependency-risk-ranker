# Dependency Risk Ranker

**Which of my dependencies will ruin my weekend?**

Ranks the 40 packages in `requirements.txt` by risk, relative to the top 5,000 PyPI packages, for a service
that runs on Python 3.12 on Linux, and recommends an action for the 10 riskiest. Package data comes only from
`https://pypi.org/pypi/<name>/json`. The result is deterministic and explained per package.

## Results
- [data/results/report.md](data/results/report.md): the report: overview, ranking of all 40 packages with raw
  and normalized signals, the top 10 recommendations with their evidence and alternatives, methodology and
  limits.
- [data/results/report.json](data/results/report.json): the same analysis in full, with values as computed.

## Quick start
Requires Python 3.11 or newer. Installing the dependencies may need internet access; after that, the
analysis and the tests run offline from the data in the repository.

```
python -m venv .venv
.venv\Scripts\activate          # Linux or macOS: source .venv/bin/activate
python -m pip install -e ".[dev]"
python -m dependency_risk score
python -m pytest
```

`score` takes about 13 seconds. It prints a short summary (critical findings, the top 10 and the file paths) and
writes `data/results/report.md` and `report.json`. Another requirements file:

```
python -m dependency_risk score --requirements other.txt --output data/results/other
```

Packages of another requirements file that are not in the snapshot are reported as missing
(`COLLECTION_FAILED`, no Risk Score). They are not collected automatically.

`requirements.txt` is input data. **Do not install it.** `packaging` is pinned (24.2) because its version,
specifier and wheel-tag rules affect the results.

## How it works
1. **Baseline snapshot** (`data/prepared/snapshot/`): the PyPI metadata of the first 5,000 packages of
   https://hugovk.github.io/top-pypi-packages/ and of the 40 packages, collected once and frozen with a reference
   time. The current snapshot has 4,999 of 5,000 baseline packages (`aaaaaaaaa` returns HTTP 404) and all 40.
2. **Processing** (`data/prepared/processed/`): the signals of every baseline package, their statistics, and the
   package texts used for recommendations. Each file records what it was built from and is checked before use.
3. **Scoring:** each package's three signals (Environment Lag, Project Release Age, Distribution Status) are
   placed against the baseline as percentiles and combined into a Risk Score from 0 to 100. Critical findings
   (no usable release, no release the requirement allows, a reported vulnerability) put a package first but
   never change its score.
4. **Recommendations:** for the top 10, from PyPI metadata only: Upgrade, Pin, Remove, Replace, Review or Do
   nothing, each with its evidence and what remains unverified. Nothing is changed automatically.

The target environment (CPython 3.12.0, Linux x86_64, glibc 2.28) is in `config/target.json`. The same
requirements file, snapshot, configuration and code always give the same bytes. Full definitions, experiments
and limits: [RISK_MODEL.md](RISK_MODEL.md).

## Refreshing the data
Not needed to reproduce the results. A refresh changes the baseline and therefore the scores.

```
python -m dependency_risk fetch                      # about 5,000 requests, about 30 minutes
python -m dependency_risk fetch --resume             # continue, or retry what failed
python -m dependency_risk fetch --finalize-partial   # save what was collected; requests nothing
```

`fetch` saves a new snapshot in `data/.cache/staging/<id>/` and the raw responses in `data/.cache/raw/<id>/`;
the active baseline is not touched. To use the new snapshot, replace the files in `data/prepared/snapshot/`
with the staged ones, then run `python -m dependency_risk process` (about 1 to 2 minutes) and `score`. Processing
detects that the snapshot changed and rebuilds the processed files; the texts need the raw responses of the
same collection. This manual procedure has not been tested end to end: back up `data/prepared/` before
replacing the snapshot.

- **Retries:** up to 5 attempts for network errors, unusable responses, HTTP 408, 425, 429 and 5xx. Other
  HTTP errors fail at once. `Retry-After` pauses all workers; above 60 seconds the collection stops.
- **Stopping and resuming:** Ctrl+C, or 20 consecutive failures, stops the run; it can be resumed within 24
  hours, and finalized at any time. Stored files are checked again on resume.
- **States:** `COMPLETE` (every package collected) or `PARTIAL` (some failed, finalized explicitly). A partial
  snapshot lists its failures, and the report shows its coverage.

## Data
| Path | Content | In Git |
|---|---|---|
| `data/prepared/snapshot/` | `manifest.json` (times, sources, coverage, failures, checksums), `baseline.json` (the ordered package list), `packages.jsonl.gz` (selected fields as PyPI returned them) | Yes |
| `data/prepared/processed/` | `baseline_signals.json`, `statistics.json`, `recommendation_metadata.json.gz`; `run_info.json` (time and duration of the last computation) | Yes, except `run_info.json` |
| `data/results/` | `report.md` and `report.json` of `requirements.txt` | Yes, these two files only |
| `data/.cache/` | Raw responses, open and staged runs | No |

`.gitattributes` keeps the data files byte-identical on checkout, also on Windows.

## Documents
- [RISK_MODEL.md](RISK_MODEL.md): definitions, assumptions, experiments, decisions and limits of the model
- [HOW_I_BUILT_IT.md](HOW_I_BUILT_IT.md): how the project was built with AI, and who decided what

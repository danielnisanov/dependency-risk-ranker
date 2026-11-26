# Notes

Temporary work log. It becomes `HOW_I_BUILT_IT.md` before submission.

**All attribution is provisional until I review it.** me = the author. Claude = proposed by Claude. Approving a
proposal does not make it mine.

## Division of work
- **me**: direction, risk definition and model decisions, requirements and corrections for every stage, approval
  of every commit, and all pushes.
- **ChatGPT**: AI-assisted technical reviewer and design advisor. It helped with planning, comparing alternatives,
  reviewing code and challenging decisions. I made the final decisions and approved each move between
  stages. Ideas and findings from that work are listed under "me".
- **Claude Code in VS Code**: project skeleton (first two commits after the initial one).
- **Claude Code in the desktop app**: exploration spike, code, tests, data collection and document drafts of
  stages 1 to 6, after my approval of each plan.

## Stages

| Stage | Result | Checked by |
|---|---|---|
| Spike | 40 packages and a systematic sample of 250. Scripts stay outside the repository. | Re-analysis without new requests, which found errors in the first pass |
| 1-3 Target, versions, signals | Extraction with tests | 290 spike packages, injected bugs, Python 3.11 and 3.13, clean install |
| 4 Fetch, snapshot | Resumable fetch, immutable snapshots | Ten-package trial, real Ctrl+C and resume, injected bugs |
| 5 Full collection | 4,999 of 5,000 packages and all 40 targets. `aaaaaaaaa` (rank 3,892) returns HTTP 404, also after a resume. | Snapshot equals raw data for every package; loads without cache or network; damage detected |
| 6 Data layout, baseline signals | One `data/` directory with one active Prepared Baseline. 5,000 records, 13 packages without a candidate, no uncertain candidate. | Byte-identical on Python 3.11 and 3.13; equals extraction from raw data for 400 random packages; compared with the spike; checksums unchanged by every move |
| 7 Statistical analysis | Research: distributions, overlap, placement of the 40, normalization methods (report and script in `data/.cache/research_archive/statistical_analysis/`). Product: `statistics.json` and strict empirical percentiles. | Statistics from the baseline only. The 40 packages x 3 signals equal the research placement in all 120 cases. Rebuilding statistics extracts nothing. Identical file on Python 3.11 and 3.13. |
| 8 Risk model | Risk Score (RMS of three normalized signals, equal weights, 0 to 100), FULL / PARTIAL / UNAVAILABLE coverage, Treatment Priority. Experiment: mean against RMS. | Scores of the 40 equal the experiment exactly; ranking repeatable; 566 tests on Python 3.11 and 3.13; injected bugs caught |

Code review by ChatGPT (stage 8), three changes to `scoring.py`, all accepted by me:
- A partial score now also requires a normalized Distribution Status. Before, `NO_CANDIDATE` with no baseline
  statuses to place it against raised `TypeError`; it is now `UNAVAILABLE`. The extraction reports
  `NO_CANDIDATE` only when there is certainly no environment candidate, so no further check was added.
- `CRITICAL_FINDINGS` lists the three approved findings explicitly, so a finding added later for information
  cannot change the priority by itself.
- The `risk_score` docstring now states that all three scores are required and that it returns None otherwise.
Three tests were added; the first fails with `TypeError` on the previous code. 566 tests pass on Python 3.11
and 3.13, and the scores, coverage and ranking of the 40 packages are unchanged.

End of stage 8: as decided, `baseline_signals.json` (3.1 MB) and `statistics.json` (28 KB) are now in Git, so a
clean copy can score without computing anything. `run_info.json`, `data/.cache/` and the research archive stay
local. A clean copy without cache or network loaded both files, reported them up to date, and ranked the 40
packages identically, also with `core.autocrlf=true`. `.gitattributes` keeps the processed files byte-for-byte
identical on checkout, like the snapshot.

Estimates and measurements:

| | Estimate | Measured |
|---|---|---|
| Collection time | 10-20 minutes | 33 minutes |
| Raw data, compressed | 360 MB | 278 MB |
| Snapshot | 38 MB | 30 MB |
| Baseline extraction | 5 minutes | 64 seconds; 102.6 seconds on the recomputation below |
| Baseline signals file | 2.8 MB | 3.1 MB |

Final check of stage 6, offline: the signals file was moved aside and computed again from the active snapshot.
The new file was byte-for-byte identical (SHA-256 `86095fe7...`). `run_info.json` was created and matched the
signals file, the snapshot id and the package counts (5,000; 4,999 extracted). It records 102.6 seconds, which
covers extraction and saving but not loading the snapshot (about 3 seconds). A second `process` computed
nothing and left both files unchanged.

Compared with the spike one day earlier, 14 of 290 packages published a new release. Lag, Distribution Status and
yanked counts did not change for any of them.

## Decisions

| Decision | Why | Proposed by |
|---|---|---|
| Save a baseline snapshot instead of recomputing it | Results stay deterministic over time | me |
| Refresh the data periodically | A run a year from now should not rely on old data | me |
| Account for the target, Python 3.12 on Linux | Required by the assignment | me |
| Freeze the 40 packages and the reference time too | Otherwise scores still drift | Claude |
| Separate `fetch` and offline `score`; dated snapshots; manual refresh | Reproducible and simple | Claude |
| Target environment in configuration; glibc 2.28 | The assignment does not specify it; 2.28 is an assumption | me (configuration), Claude (glibc) |
| Do not claim to know what pip installs; use a metadata-based candidate | Needs a full dependency resolver | me |
| Separate LER, EC and RC | The baseline has no requirements | me |
| Stable first, pre-release as fallback, separately for LER, EC and RC | Closer to pip, and no package is dropped | me |
| Explain why newer versions were rejected | The same lag can have different causes | me |
| Four signals, of which Yanked Ratio is a candidate | Few, reliable and explainable | me and Claude |
| Three scored signals: Lag, Age, Distribution Status. Yanked Ratio and its counts are context only. No new signals. | Stage 7 data; simplicity and the time left | me, after Claude's recommendation |
| Normalize with the strict empirical percentile, from the baseline only | Readable, bounded, ties handled; see RISK_MODEL.md section 11 | me, after Claude's recommendation |
| Statistics in their own file, built from the saved signals; method name and version recorded | Rebuilding them never needs an extraction | me (requirement), Claude (design) |
| Risk Score = 100 x RMS of L, A, D | One extreme signal must not be cancelled by good results elsewhere, and every signal still contributes | me |
| Maximum rejected | It ignores the other signals and cannot show risk factors adding up | me |
| Equal weights | Meaningful weights need research and data on real failures, which we do not have | me |
| Risk Score and Treatment Priority are separate; critical findings order the packages but never change the score | A finding is a fact, not a degree | me |
| Partial score (2/3) only when the environment candidate is certainly absent; otherwise no score, and the package is still listed | Missing data must never look like low risk | me |
| Dependency risk is not scored, and dependencies are not counted | A count says nothing about quality | me and Claude |
| No candidate and known vulnerabilities are critical findings, separate from the score | An average must not hide them | me |
| Missing data is N/A or unknown, and failures are never incompatibility | A data problem is not a risk signal | me |
| Malformed data never hides a valid vulnerability or a signal that can still be computed | Keep what is reliable | Claude |
| Merge versions that are equal under PEP 440 | `pillow` listed one pre-release twice | Claude found it, I decided |
| Scored signals never depend on the requirement | The baseline comparison must be fair | me |
| Standard library only for fetching; one file per package is the checkpoint | No extra dependency or database | Claude |
| The 40 stay in the baseline; lists are merged only to avoid duplicate requests | The assignment defines the baseline | Claude, refined by me |
| Wide compact snapshot, raw data local | The model can change without a new fetch | Claude |
| `IN_PROGRESS`, `COMPLETE`, `PARTIAL`, with explicit partial finalization | A few failures must not block all the data | me (rejected Claude's all-or-nothing rule) |
| Resume within 24 hours; a stopped run can always be finalized as `PARTIAL` | One period, without losing data | Claude (limit), me (finalizing) |
| Stored files, not the recorded state, decide what a snapshot contains | The manifest must match the data | me |
| `--restart` asks before deleting | Protects collected data | me |
| Finalize as `PARTIAL` and do not replace `aaaaaaaaa` with package 5,001 | The assignment defines the first 5,000 | Claude, approved by me |
| `.gitattributes` keeps snapshot bytes | With `core.autocrlf=true` the checksum would fail for reviewers on Windows | Claude |
| One `data/` directory: `.cache`, `snapshots`, `processed`, `results` | Data is separate from code | me |
| Process the baseline once and reuse it; readable JSON | Unchanged data is not computed again | me |
| Baseline signals are independent of any project | Other `requirements.txt` files will be supported | me |
| Processed data records its snapshot, target, code checksum and `packaging` version | Stale data is never used silently | me (requirement), Claude (code checksum) |
| Interactive command line as the final interface, as a thin layer | Simple to use, no UI libraries | me |
| One active Prepared Baseline (snapshot, signals, statistics, run info), replaced as a whole after validation | Keeping historical versions adds complexity the assignment does not need | me |
| All of it under one parent directory, `data/prepared/` | Two renames swap it safely; separate directories could be left half replaced | Claude |
| `fetch` saves new snapshots in staging and never touches the active baseline | Active data stays valid while a refresh runs | Claude |
| `run_info.json` (when, how long) apart from the signals file, shown only if it matches the signals | The signals file stays deterministic | me (requirement), Claude (matching rule) |

## Stage 7 findings
From the 4,999 collected baseline packages; details in the research report.
- **Environment Lag**: positive for 24 packages (0.5%), N/A for the 13 without a candidate. 14 lags come from
  releases that exclude Python 3.12, 10 from wheels that need a glibc newer than 2.28. Lagged packages are active
  (median age 30 days). `futures` (2,450 days) has the second-largest lag in the baseline.
- **Project Release Age**: discriminates well (median 79 days, P90 1,454, P99 3,642). Alone it flags `pathlib`,
  `nose` and `enum34`.
- **Distribution Status**: 95.2% wheel, 4.6% sdist only, 0.3% no candidate. Half of the sdist-only packages are
  older than four years (8% of wheel packages), so it overlaps with age in the tail.
- **Yanked Ratio**: 79% zero, Spearman 0.99 with the yanked count, and packages with a yanked release are younger
  (median 29 against 121 days). Any yanked release puts a package above 79% of the baseline, so `numpy`,
  `pydantic` and `sqlalchemy` would rank above 80%.
- Other overlaps are negligible (|rho| at most 0.22).

Claude recommended the strict percentile, keeping Age, Distribution Status and Lag, and dropping Yanked Ratio
from the score. I approved all of them and decided not to add signals.

Implementation: `statistics.json` is 28 KB. Building it takes well under a second; loading it checks the
signals it came from and rebuilds it in memory to compare. The highest baseline age (7,123 days) scores
0.9998, not 1.

Code review by ChatGPT (stage 7): `STATUS_ORDER` was derived from the order in which `DistributionStatus` is
defined, so reordering the Enum would have silently changed the scores. It now lists the three categories
explicitly, and a test checks the severity order. `statistics.json` and every score stayed the same. The review
also found that `processing.py` reads `baseline_signals.json` more than once per run; I decided not to optimize
it, because it does not affect the results and never causes a new extraction.

## Stage 8 experiment: mean against RMS
Script, numbers and report in `data/.cache/research_archive/aggregation/`. No decision yet.
- **Alternatives**: arithmetic mean `(L + A + D) / 3` and root mean square `sqrt((L² + A² + D²) / 3)`, on the
  three normalized scores. I rejected the maximum because it ignores the other signals and cannot show several
  risk factors adding up.
- **My reason for leaning to RMS**: one extreme signal deserves attention even when the others are low; a
  serious problem in one dimension is not cancelled by good results in another. Statistical extremeness is
  still not proof of real risk.
- **Results**: identical ranking of the 40 (Spearman 1.0), because 37 of them have only one non-zero score. RMS
  raises single-signal packages by about 1.73 (`pathlib` 0.33 to 0.58). In the baseline (4,986 packages)
  Spearman is 0.99999, the top 100 are identical, and the largest move is 155 places: young sdist-only packages
  fall below old wheel packages under RMS. Synthetic: (1, 0, 0) scores 0.333 under the mean and 0.577 under RMS,
  above (0.5, 0.5, 0.5).
- **Limits found**: Lag and Distribution Status are nearly binary after normalization. A one-day lag scores
  0.995 and would move `flask` from 12th to 4th under either formula. This comes from the normalization of a
  mostly-zero signal, not from the formula.
- **Claude's recommendation**: RMS is suitable for the stated view, with raw values always shown next to the
  score and the near-binary behaviour of Lag stated as a limit.

## Tried, not adopted
- **Scoring experiment in the spike** (sample of 247): the mean of percentiles ranked `nose` 36th and `enum34` 23rd
  of 40; a rarity score (`-ln` of the share of the baseline that is at least as bad) ranked them 8th and 12th.
  The comparison was not clean, because the way signals were combined inside a dimension also changed. Nothing
  was chosen. To be decided on the full baseline.
- **Signals**: see "Signals considered and rejected" in RISK_MODEL.md.
- **Mid-rank percentile** (stage 7): gives the most common, risk-free value a large score (lag 0 scores 0.498).
- **Several dated snapshots with a choice between them** (implemented in stage 6, then removed): they allow
  comparing data over time and reproducing old reports. I dropped them because they need selection logic,
  more tests and more storage, and the assignment needs one current baseline. Removing them deleted the
  snapshot choice from the command line and its tests. Determinism is unaffected.

## Planned
- **Full refresh** (stage 11): fetch with resume, a new snapshot, signals and statistics, all built in
  `data/.cache/staging/` and validated against each other. A partial collection shows its coverage and needs
  approval. Then the active baseline is replaced with two renames on the same disk, with recovery if the
  process stops in between. Old data is deleted only after the new data is validated in its final place.
  The research archive is never deleted.
- **Interactive command line** (stage 11): shows the active baseline (snapshot id, reference time, coverage,
  processing time and duration), the default report, a check of another requirements file, a full refresh
  and an offline reprocessing with estimates from measured runs and approval first, progress, and exit.
  No snapshot selection.

## Open questions
- Recommendation rules and output format (stage 9 and 10). The report should show raw values next to scores
  and state the near-binary behaviour of Lag and its glibc sensitivity.
- How scoring treats a partial snapshot, beyond explicit approval and showing the coverage.
- Whether the submitted `run_info.json` is committed.

## AI mistakes caught
Only real ones. Made by Claude in the desktop app unless stated otherwise.

| Mistake | Caught by |
|---|---|
| Treated few listed owners as risk. `flask`, `click` and `jinja2` list none because an organization owns them. | me; confirmed by the spike data |
| Claimed we could tell which version pip would install | me |
| Dropped baseline packages that have only pre-releases | me |
| Chose a score formula before deciding what to measure | me |
| Said EC equals RC because no requirement has an upper bound. A lower bound can also exclude EC. | me |
| Let an unreadable wheel name turn a data problem into an environment lag | me |
| The same unreadable name could fail a package only when it had a requirement, so a scored signal depended on it | Claude, while implementing my rule |
| Reported mixed Python metadata as "declared compatible" | me |
| A run stopped for 24 hours could be neither resumed nor finalized, although the message said it could | me |
| Parallel `Retry-After` waits: only one worker's wait was saved | me |
| A damaged file that could not be replaced was counted twice | Claude, reviewing its own code |
| Said `aiohttp` 4.0 pre-releases were rejected only as pre-releases. They are also yanked. | A failing test |
| Stage 7: a first classifier of lag causes matched "3.13" in `requires_python` text and called upper bounds exclusions, so the `pyside6` family looked Python-excluded instead of glibc-limited. Replaced by the product's own file rules. | Claude, because it contradicted the spike's glibc evidence |
| Stage 8: a scoring test expected a sdist-only score of 0.75 in a five-package test baseline; the correct share is 3/5 = 0.6. Only the test was wrong. | The test failed on its first run |
| Spike: unstated glibc 2.39, reference time before the download, two states mixed | Claude, when I asked for a detailed breakdown |
| An early version of these notes credited me with a Claude proposal (Claude Code in VS Code) | Claude in the desktop app |

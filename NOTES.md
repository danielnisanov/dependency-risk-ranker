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
| 9 Recommendations | Decision order, evidence types and alternatives scored with the same model; recommendation texts (summary and description) from local raw data. Final review: simpler rules, vulnerability handling, priority-based comparison of alternatives. | 692 tests on Python 3.11 and 3.13; scores, ranking, findings, actions and data checksums unchanged; identical output on both Pythons, on repeated runs and from a clean copy without cache or network; 20 injected bugs caught |

| 10 Report | `score` command: one analysis written as `report.md`, `report.json` and a terminal summary, in `data/results/` | 699 tests on Python 3.11 and 3.13; ranking, scores, findings and the 10 recommendations equal stage 9; identical bytes on both Pythons and on repeated runs; network and cache blocked |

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

## Stage 9 feasibility: recommendations
Research only; scripts and output in `data/.cache/research_archive/recommendations/`. No decision yet.

**Metadata available.** In the snapshot: release history, `requires_python` per file, yanked flags and reasons,
classifiers, `requires_dist`, project URLs, vulnerabilities with `fixed_in`. Only in the local raw data:
`summary` (0.3 MB for the baseline) and `description` (42.6 MB), ownership, vulnerability details.

**Generic rules tested on the baseline (4,999 packages):**
- *Latest release only for older Python* (`requires_python` upper bound below 3.12): 5 packages, all backports
  (`dataclasses`, `backports-asyncio-runner`, `typing`, `futures`, `backports-strenum`). Reliable basis for
  "remove".
- *Known vulnerability*: 10 packages. "Upgrade" needs a usable version in `fixed_in`; `pycrypto` has none.
- *Newer releases need a newer Python* (16) or *environment lag* (24): basis for "pin to the newest usable
  version".
- *"backport" in the summary or description*: 28 and 31 packages, with false positives (`pydantic`, `gevent`,
  `typing-extensions`). Not reliable enough to recommend removal.

**Top 10, facts in metadata against general knowledge:**
- From metadata alone: `typing` and `futures` can be removed (their projects exclude Python 3.12); `pycrypto`
  should be replaced, because no release fixes its vulnerabilities, but no alternative is named; `six`, `mock`,
  `jinja2`, `retrying` support 3.12 and show no problem.
- Only in description text: `pathlib` says it is unmaintained and part of the standard library since 3.4
  (and suggests `pathlib2`); `typing`, `futures`, `mock` say they are in the standard library.
- Only general knowledge: `pycryptodome` for `pycrypto`; `nose` is unmaintained and fails on recent Python,
  `pytest` replaces it; `enum34` duplicates the standard `enum`; `tenacity`, also in the requirements, is the
  maintained fork of `retrying`.

**Limits:** no installed versions, so "upgrade" can only mean "require at least version X"; no knowledge of how the
code uses a package, so "remove" and "replace" always need a code check. "Replace with X" cannot be derived from
structured metadata.

Claude's recommendation: metadata rules first (vulnerability, no candidate, Python upper bound, lag, otherwise
do nothing), each with its evidence. Optionally a small, documented table of known alternatives, labelled as
knowledge and used only to name X, never for the score or the ranking.

**Decision (me):** no manual table of alternatives, no AI at run time and no semantic search. Recommendations
may use PyPI JSON metadata only.

**Explicit statements in the raw metadata** (offline; scripts and full quotes in the research folder):
- `Obsoletes-Dist` and `Provides-Dist` never appear in the JSON API responses; only `provides_extra` does.
  So no package declares in structured form what it replaces.
- Top 10, own text: `futures` ("Python 3 users should not attempt to install it, since the package is already
  included in the standard library"), `typing` ("installing this package has NO EFFECT"), `pathlib` ("this
  backport module isn't maintained anymore"; "pathlib is now part of the standard library"; it also suggests
  `pathlib2`, itself a backport for old Pythons), `mock` ("now part of the Python standard library, available as
  `unittest.mock`"). `enum34` says only "backported" in its summary. `pycrypto`, `nose`, `six`, `jinja2` and
  `retrying` state nothing relevant. `project_urls` add nothing.
- Other baseline packages: `urllib3-future` writes that PyCryptodome "can act as a drop-in replacement for
  PyCrypto"; `pycryptodomex` that "PyCryptodome is a fork of PyCrypto" (a fork is not a statement of
  replacement); `pycryptodome` itself does not mention PyCrypto. `path` matched "drop-in replacement for
  pathlib.Path", which is about the standard module, not the `pathlib` package: a false link. Nothing names a
  replacement for `nose`, `retrying` or `six`.
- A strict phrase ("now part of the standard library", "already included in the standard library", "lives in
  the stdlib") matched exactly 4 of 4,999 baseline packages, all genuine: `futures`, `mock`, `pathlib`, `typing`.
  The phrases were chosen after reading these texts, so recall on other packages is unknown.

**Conclusion:** deterministic rules can support "remove" from metadata (the Python upper-bound rule, and the
strict standard-library phrase). They cannot reliably name a replacement X: the only explicit statement
(`pycrypto`) comes from a third party, and simple patterns also produce false links.

### Stage 9 implementation
- **My decisions:** PyPI JSON metadata only; no manual table of alternatives, no AI at run time, no semantic
  search. Use the existing risk model to evaluate alternatives, and match each recommendation to the factors
  that drove the score (both my idea). Keep `summary` and `description` in `recommendation_metadata.json.gz`,
  extracted from the local raw data without new requests.
- **Claude's first implementation, approved by me:** the first decision order and evidence types; a pointer
  counts only with a PyPI link; the rule that finds whom a statement is about; age alone gives Do nothing; lag
  never gives Pin. Several of these were corrected in the final review below.
- **Texts file:** 4,999 packages, 70 without a summary. 44.5 MB uncompressed, 11.7 MB compressed. Built in about
  20 seconds from local raw data, checked against the snapshot (id, packages checksum, reference time, and each
  package's download time). The snapshot, signals and statistics did not change.
- **Top 10 of the first implementation:** `pycrypto` Replace with `pycryptodome`; `typing`, `futures`,
  `pathlib`, `mock` Remove; `nose`, `enum34`, `six`, `jinja2`, `retrying` Do nothing.

### Stage 9 final review
- **Who:** the idea of evaluating alternatives with the risk model and matching recommendations to the score's
  drivers is mine. The first implementation and its own decisions were Claude's. The review and the corrections
  below came from my review with ChatGPT. Choosing simplicity, reliability and quality over coverage is my
  decision. Claude verified each reported problem against the code before fixing it; all were confirmed.
- **Corrections (from my review):** versions compared as versions, not strings; only versions listed in
  `fixed_in` count as fixes, by every report; Upgrade only for a concrete benefit (a listed fix, or a compatible
  wheel); alternatives compared by Treatment Priority before score; only publisher evidence can recommend,
  third-party and fork evidence give Review; standard-library and maintenance statements must be about the
  package itself; negations and wrong subjects ignored; a deprecated method is not an unmaintained project;
  backports give Review; a decision order of five steps; Review and Do nothing address no finding; Python
  upper bound only when every file states one; a stricter check of `recommendation_metadata.json.gz`.
- **Claude's own decisions in this review (to approve):** a clause ends at `,` `;` `:` only before a space,
  so a URL does not split it; Remove needs a stated Python version, else Review; a backport is read from the
  summary only and ignored if it names a Python newer than the target; an equal score is not preferable; an
  alternative not in the snapshot is to review; the fix is the lowest listed release, pre-releases included,
  because it is listed explicitly; the baseline share in Do nothing is rounded down to one decimal, so a
  package is never "older than 100%"; the expected package names are the baseline and requirement names minus
  the absent ones, read from the manifest (reading the snapshot again cost 3.3 seconds).
- **Not changed:** the risk model, scores, ranking, findings, `signals.py`, `versions.py`, `scoring.py` and all
  data files. `recommendation_metadata.json.gz` was not rebuilt.
- **Top 10 after the review:**

| # | Package | Before | After | Why |
|---|---|---|---|---|
| 1 | `pycrypto` | Replace `pycryptodome` | Review | `KNOWN_VULNERABILITY`, no listed fix. `pycryptodome` (score 3.7, no critical findings) is only stated by a third party (`urllib3-future`) and as a fork (`pycryptodomex`), so it is to review. |
| 2 | `typing` | Remove | Remove | "in Python 3.5 and later, the typing module lives in the stdlib" |
| 3 | `futures` | Remove | Remove | Python 3 and "already included in the standard library" |
| 4 | `pathlib` | Remove | Remove | Python 3.4. `pathlib2` (publisher pointer, 53.3 against 57.6) is listed as recommended, but Remove comes first. |
| 5 | `nose` | Do nothing | Do nothing | 4,194 days, older than 99.5% of the baseline; no other evidence |
| 6 | `enum34` | Do nothing | Review | Its summary says it is a backport of the Python 3.4 `enum` |
| 7 | `six` | Do nothing | Do nothing | 720 days, older than 79.9% |
| 8 | `mock` | Remove | Remove `unittest.mock` | Python 3.3, "available as unittest.mock" |
| 9 | `jinja2` | Do nothing | Do nothing | 629 days, older than 78.3% |
| 10 | `retrying` | Do nothing | Do nothing | 479 days, older than 74.0% |

- **Run time:** about 14 seconds for the 40 packages, unchanged. Loading the texts takes 0.6 seconds.
- **Complexity:** the decision has five steps instead of seven, without special cases per driver, and the text
  rules are stricter. The code is longer (about 410 to 518 lines of `recommendations.py`), mostly for the
  priority comparison of alternatives, the subject check and the explanation texts. No new data or source.
- **Limits:** see RISK_MODEL.md section 13. `nose` is still not flagged beyond its age, an honest outcome of the
  metadata-only decision.

### Stage 9 acceptance corrections
- **Who:** the product requirements are mine: help the user as far as the available data allows, reduce the work
  left to the user, prefer short, practical, decision-oriented recommendations, and separate what the system
  can assess from checks that need the application itself. The acceptance review and the five corrections
  came from my review with ChatGPT. The implementation is Claude's.
- **Corrections:** (A) `vulnerability_status` and the reported identifiers are in every result and named in the
  explanation, with the affected version and whether a fix is listed. (B) An alternative to review becomes
  "Evaluate replacing with X", with its score against the original, critical findings, wheel, the source and
  strength of the evidence, and the check to make ("verify API compatibility"). (C) Do nothing becomes
  "Retain for now", with the findings (compatible metadata, age, baseline share) and "Runtime compatibility has
  not been verified", instead of asking the user to repeat the check. (D) Remove names the target Python and,
  when known, the module and the import change; a backport names the Python version of its feature and says it
  may be redundant. (E) An Upgrade or Pin to a pre-release says it is not stable.
- **Not changed:** the five decision steps, every action and target of the 40, scores, ranking, findings, the
  text extraction and all data files.
- **Claude's own decisions (to approve):** a new `recommendation` field holds the short action line, so the
  internal action (`REVIEW`, `REMOVE`) stays as it is; one identifier per vulnerability, the first alias of each
  group PyPI reports; with several alternatives to review, all are named in the recommendation and the first
  is described; for Review, the first remaining problem gives the recommendation; the "Compatible distribution
  metadata" sentence of Do nothing relies on Do nothing being reached only without lag and without sdist only;
  a missing vulnerability report is not mentioned in the explanation, only in `vulnerability_status`.
- **Top 10, actual output** (actions unchanged): `pycrypto` "Evaluate replacing with pycryptodome" (2 reported
  vulnerabilities in 2.6.1, CVE-2013-7459 and CVE-2018-6594, no listed fix; 3.7 vs. 79.6; third-party
  evidence); `typing`, `futures`, `pathlib` "Remove and use the standard library"; `nose`, `six`, `jinja2`,
  `retrying` "Retain for now"; `enum34` "Review dependency necessity"; `mock` "Migrate to unittest.mock".
- **Run time:** about 10.5 seconds for the 40 packages (14 earlier in the session, with a colder disk cache).

### Stage 10 report
- **My decisions:** Terminal + Markdown + JSON, for time, simplicity, readability and fit with the assignment;
  no HTML, user interface, charts, server or new libraries. The report structure (overview, ranking, top 10,
  methodology and limits) and its title come from my plan.
- **Claude's decisions (to approve):** `recommendations.analyze` returns the full ranking and the
  recommendations from one extraction, so no format computes anything again and the run takes about 13
  seconds instead of two extractions; the JSON keeps each ranking entry as `scoring.assess` returns it, plus
  the requirement, and the recommendations as they are; the report has no creation time, so it is
  byte-identical for the same inputs; the shared caveat is
  stated once above the recommendations instead of ten times; the Lag limit (nearly binary, glibc dependent),
  an open question from stage 8, is stated in the report's limits.
- **Reports in Git (my decision):** the assignment asks to submit the results for the original
  `requirements.txt`, so `data/results/report.md` and `report.json` are committed; other output in
  `data/results/` stays ignored. Claude had proposed keeping the whole folder ignored.
- **Checks:** every package and recommendation appears in both files; Markdown and JSON agree; missing values
  show as `n/a` and `null`; critical findings come first and are listed under "Needs immediate attention";
  another requirements file works; the command works without raw data or network.
- **Limits:** Markdown tables are wide; evidence quotes keep the package's own markup.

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
| Stage 9: the first standard-library phrase scan required single spaces and missed `futures`, whose sentence breaks across lines. | Claude, because the earlier inspection had shown the sentence |
| Stage 9: a first version attributed a statement about an uncollected package to the package that made it, so a third party could appear to replace the original itself | Claude, while reviewing the rule before testing |
| Stage 9: the check that prevents pinning a vulnerable version could never trigger, because it relied on RC, which is absent in that case | Claude, through an injected bug the tests did not catch; fixed with the reported version |
| Stage 9: a pattern was written with a control character instead of `\b` by an editing script, so "This project is ..." statements were missed | A failing test |
| Stage 9: compared versions as strings, treated `fixed_in` as a range, upgraded when EC was only newer, recommended alternatives by score alone, counted statements about other modules, negations and deprecated methods, and could return a Python bound early | me, in my review with ChatGPT; confirmed by Claude against the code |
| Stage 9 review: the new clause rule split at the colon of a URL and lost the `urllib3-future` statement about `pycryptodome` | Claude, by comparing the new output with the previous one |
| Stage 9 review: the first stricter name check forgot that requirement packages outside the baseline are also collected | A failing test |
| Stage 9 acceptance: the new test class had the name of an existing one, so Python replaced it and its tests did not run | Claude, because the number of tests did not grow |
| Stage 10: the first report text defined the signals and the percentile loosely ("days since the latest release", "share with a lower value") | Claude, by checking the text against RISK_MODEL.md before the tests |
| Spike: unstated glibc 2.39, reference time before the download, two states mixed | Claude, when I asked for a detailed breakdown |
| An early version of these notes credited me with a Claude proposal (Claude Code in VS Code) | Claude in the desktop app |

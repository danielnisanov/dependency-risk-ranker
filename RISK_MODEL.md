# Risk model: signal definitions

What we measure, how each signal is normalized, and how the normalized signals become a Risk Score and a
Treatment Priority.

Dependency risk is the relative operational exposure of relying on a Python package in a defined
target environment, based on PyPI metadata. It is not a probability of failure or a measure of quality.

## 1. Shared definitions

| Term | Definition |
|---|---|
| Target | CPython 3.12.0, Linux, x86_64, glibc 2.28. Assumptions beyond "Python 3.12 on Linux", read from `config/target.json`. |
| Baseline | The first 5,000 packages of the list by downloads, unique after name normalization. Required packages that are in the list stay in it, and each package is requested once. The list is stored with the snapshot and never updated. |
| Reference time | UTC time at which the collection ended, never before the last download. Stored in the snapshot. Never the time of scoring. |
| Release | One logical version. Version strings that are equal under PEP 440 (`3.1.0rc1`, `3.1.0.rc1`) are one release with all their files. Invalid version strings are never merged. |
| Release date | Earliest upload time among all files of the release |
| Distribution | A file of type `bdist_wheel` or `sdist`. Other file types are not distributions. |
| Usable distribution | Not yanked, `requires_python` does not exclude the target, and either an sdist or a wheel whose tags match the target |
| Yanked release | Has at least one distribution, and every distribution is yanked |
| Eligible release | Valid PEP 440 version with at least one distribution that is not yanked |

## 2. Reference versions

| Version | Condition | Ignores |
|---|---|---|
| Latest Eligible Release (LER) | Eligible | Target and requirement |
| Environment Candidate (EC) | Eligible, with a usable distribution | Requirement |
| Requirement Candidate (RC) | As EC, and satisfies the requirement | Nothing |

For each of the three separately: the highest stable release that meets the condition, or the highest
pre-release if no stable release does. Baseline packages have no requirement, so they have no RC.

**Uncertain candidates.** If a release that would be preferred over the candidate has a wheel whose filename
cannot be read, that release might have been the candidate. The candidate is then marked uncertain. The same
applies when no candidate was found: its absence is uncertain, and whatever depends on it is N/A.

This is a per-package metadata estimate. It does not resolve dependencies, build, install, or run anything.

## 3. Scored signals

Three signals. They never depend on the requirement, so the 40 packages and the baseline are measured
identically. No further signals will be added: the set is kept small and explainable.

| Signal | Definition | Missing or edge cases |
|---|---|---|
| Environment Compatibility Lag | `max(0, date(LER) - date(EC))`, whole days. Not negative when an older version has a later maintenance release. | N/A when EC does not exist or is uncertain. Never replaced by a maximum. |
| Distribution Status | `COMPATIBLE_WHEEL`, `SDIST_ONLY` or `NO_CANDIDATE`, based on EC, in increasing severity. | N/A when an unreadable wheel might change the result, including whether a candidate exists |
| Project Release Age | `reference time - latest release date`, whole days. The latest date among all releases with files, not the date of the highest version. Includes pre-releases, yanked releases and invalid version strings. | N/A without files. A release after the reference time is an extraction failure. |

## 4. Extraction status

Only `OK` packages have signals. A failure is never reported as incompatibility.

| Status | Meaning |
|---|---|
| `OK` | Signals were extracted. `NO_CANDIDATE` is possible only here, including for a package without any files. |
| `COLLECTION_FAILED` | The metadata could not be downloaded, or the package is not in the snapshot. No risk score is made up for it. |
| `EXTRACTION_FAILED` | A required field is missing or malformed |

## 5. Critical findings

Shown separately from the score. Their effect on the ranking is not decided.

| Finding | Condition |
|---|---|
| `NO_ENVIRONMENT_CANDIDATE` | EC certainly does not exist |
| `NO_REQUIREMENT_CANDIDATE` | RC certainly does not exist, and the previous finding does not apply |
| `KNOWN_VULNERABILITY` | A record that is not withdrawn applies to the relevant version |

Findings and context describe RC for packages with a requirement and EC for baseline packages.

[PyPI documents](https://docs.pypi.org/api/json/) the project endpoint's vulnerabilities as those of "the most
recent release", which we read as `info.version`. Records sharing an id or alias count once.

| Vulnerability status | Condition |
|---|---|
| `REPORTED` | At least one valid record applies, even if others are malformed |
| `NONE_REPORTED` | All records are valid and none applies. Does not mean safe. |
| `UNKNOWN` | Otherwise: malformed data without a valid record, or the relevant version is another one, missing or uncertain |

## 6. Context, never scored

| Information | Definition |
|---|---|
| Yanked Ratio | yanked releases / releases with at least one distribution; both counts are kept. Same releases in both, including pre-releases, invalid version strings and releases that do not fit the target. N/A when the denominator is 0. Not scored (section 8). |
| Requirement Lag | `max(0, date(EC) - date(RC))`, whole days. N/A if either is missing or uncertain. |
| Rejection reasons | For releases with a higher version than the relevant one (and stable releases when it is a pre-release): `YANKED`, `PYTHON_EXCLUDED`, `NO_MATCHING_WHEEL`, `INVALID_WHEEL_NAME`, `NO_DISTRIBUTION`, `PRE_RELEASE`, `REQUIREMENT`. File reasons are listed only if no distribution is usable. |
| Python metadata | Of the usable distributions: `INVALID` if any value is invalid, otherwise `UNSPECIFIED` if any is missing, otherwise `DECLARED_COMPATIBLE`. N/A without a certain candidate. |

## 7. Missing and invalid data, per field

| Field | Missing | Invalid |
|---|---|---|
| `releases` | Extraction failure | Extraction failure |
| `filename`, `packagetype`, `upload_time_iso_8601`, `yanked` | Extraction failure | Extraction failure |
| Version string | n/a | Not selected, reported. Counts in age and yanked ratio. |
| `requires_python` | Does not exclude | Does not exclude, reported |
| Wheel filename | n/a | Not usable, reported. May make a candidate uncertain. |
| `vulnerabilities`, `info.version` | Vulnerability status `UNKNOWN`, reported | Malformed records are skipped and reported. Status as in section 5. |

## 8. Signals considered and rejected

From the exploration spike (40 packages and a systematic sample of 250, 247 of them analysed).

| Signal | Why it is not used |
|---|---|
| Candidate age, latest stable age | Nearly the same as Project Release Age in the sample (Spearman 0.99 or more where measured). Candidate age also contains the lag. |
| Release frequency | The direction of risk is unclear, and nightly or automated releases dominate it |
| Decline in activity | Needs a hand-picked window, is missing for 52 of 247, and overlaps age (Spearman -0.72) |
| Recent yanked ratio | No yank date exists, and it is missing for dormant packages |
| Major versions per year | Depends on the numbering policy. `cryptography` is at version 50. |
| Direct dependency count | A count says nothing about quality. `requires_dist` is null for 25% of the sample. |
| Owner count | Every zero belonged to an organization (`flask`, `click`, `jinja2`) |
| Development status, Python classifiers | Declarations that go stale. `pycrypto` is "Production/Stable", and `flask` lists no 3.12. |
| Yanked Ratio (scored until stage 7) | 79% of the baseline is zero, so any yanked release scores above 79%. It behaves like the yanked count (Spearman 0.99) and goes with activity: packages with a yanked release are younger (median 29 against 121 days). `numpy`, `pydantic` and `sqlalchemy` would score above 80%. Kept as context. |
| Open version requirement | All 40 packages have no upper bound, and the baseline has no requirements. Used for recommendations only. |

## 9. Evidence so far

Snapshot `20261125T141721Z`: 4,999 of 5,000 baseline packages and all 40 targets.

- 4,999 packages were extracted. `aaaaaaaaa` was not collected (HTTP 404) and has no signals.
- Distribution Status: 4,757 wheel, 229 sdist only, 13 without a candidate. The 40 have 37, 3 and 0.
- Environment Lag is N/A for the 13 packages without a candidate. No other signal is missing for a collected package.
- No candidate is uncertain. Only `j2cli` has unreadable wheel names, and they do not affect its candidate.
- Vulnerability status of the baseline: 10 `REPORTED` (`pycrypto` among them), 4,949 `NONE_REPORTED`, 40 `UNKNOWN`:
  13 packages without a candidate, and 27 whose candidate is older than the described version. Of the 40 targets:
  1 (`pycrypto`), 37, and 2 (`futures`, `typing`).
- EC and RC are the same version for all 40 packages. This is an observation, not a rule: any requirement,
  including a lower bound, can exclude EC.
- The scored signals of the 40 are identical with and without their requirement.

## 10. Known limits

- Metadata compatibility does not prove that a package installs or works. `enum34` and `pathlib` look
  compatible because they declare no limit.
- `typing` 3.7.4.3 is declared compatible although the latest release excludes Python 3.12.
- With target 3.12.0, a package that requires 3.12.1 or newer is excluded.
- The plain `linux_x86_64` wheel tag states no glibc version, so accepting it does not guarantee glibc 2.28
  compatibility. No such wheel appeared in the spike data.
- A snapshot can be `PARTIAL`. Its coverage, failures and packages that were never attempted are recorded, without
  a minimum coverage. Scoring on it will need explicit approval and will show the coverage.
- Packages are fetched over several minutes, so they are not from exactly the same moment. Each has its own
  `fetched_at`.
- An old release may mean a mature package, and a yanked release may show responsible maintenance.
- A normalized score is a relative position in the baseline, not a probability of failure. Show the raw value
  next to it: 99.8% may mean 12 years.
- Percentiles squeeze the tail: ages of 4,465 and 4,541 days score 99.80% and 99.82%. Their raw values still
  differ.
- 10 of the 24 positive lags come from wheels that need a glibc newer than 2.28, so Lag depends on that
  assumption.
- After normalization, Environment Lag and Distribution Status are nearly binary: a lag of one day scores
  0.995, and the largest (2,523 days) 0.9998. Alone, either signal gives a Risk Score of at least 55.
- The signals are not fully independent: half of the sdist-only packages are older than four years, so such
  packages can be counted twice.
- Vulnerability data covers only the version PyPI describes. For an older requirement candidate the status is
  `UNKNOWN` (`futures`, `typing`), which is not "no vulnerabilities". An empty list is not proof of safety.
- The Risk Score has no external validation: there are no data on real failures to calibrate it.
- PyPI lists the `releases` key as deprecated. The assignment's endpoint still returns it, and we depend on it.

## 11. Normalization

**Strict empirical percentile**: the share of the baseline that is strictly better than the package.

| Signal | Score of a package with value x |
|---|---|
| Environment Lag, Project Release Age | baseline values strictly lower than x / valid baseline values |
| Distribution Status | baseline packages in a strictly better category / valid baseline packages. `COMPATIBLE_WHEEL` 0, `SDIST_ONLY` 0.952, `NO_CANDIDATE` 0.997 on the current baseline. |

- Scores are from 0 to 1. Equal values get equal scores; the lowest value, usually 0, scores 0. A value above
  every baseline value scores 1; the highest baseline value itself scores just below 1.
- A missing value stays N/A and is never replaced by 0. A package that was not collected or extracted gets no
  score. Lag N/A only occurs without a candidate, which Distribution Status and a critical finding already show.
- The population is the collected baseline only: 4,986 lag values, 4,999 ages and 4,999 statuses on the current
  snapshot. The packages of a requirements file are placed against it and never change it.
- Stored in `statistics.json` as sorted values and category counts, with the checksum of the signals it was
  built from and the method version.

Why this method (stage 7): it reads directly ("older than 99.8% of the baseline"), is bounded, and handles
ties without favouring them. The mid-rank percentile was rejected because it gives the most common, risk-free
value a large score (Lag 0 would score 0.498). Rarity, `-ln` of the share at least as bad, keeps extremes
apart but has no fixed scale; it remains an option for combining scores.

## 12. Risk Score and Treatment Priority

**Risk Score** = 100 x sqrt((L² + A² + D²) / 3), with L, A, D the normalized Environment Lag, Project Release
Age and Distribution Status (section 11). Equal weights. Computed at full precision; rounding is for display.

- It is a relative risk estimate from normalized signals. It is not a probability of failure, and not a
  percentile of the combined score.
- Root mean square: one extreme signal is not cancelled by low ones (1, 0, 0 scores 57.7; 0.5, 0.5, 0.5 scores
  50), and every signal still contributes. It is never below the arithmetic mean and equals it when the three
  scores are equal.

| Coverage | When | Score |
|---|---|---|
| `FULL` (3/3) | All three scores exist | As above |
| `PARTIAL` (2/3) | Lag is missing only because there is certainly no environment candidate | 100 x sqrt((A² + D²) / 2) |
| `UNAVAILABLE` | Any other missing score: failed collection or extraction, uncertain candidate, missing data | None; the package is still listed |

A partial score is not fully comparable with a full one: it rests on two signals, and one of them
(`NO_CANDIDATE`) is already near the top. Missing values are never replaced by 0.

**Treatment Priority** orders the packages; it never changes the Risk Score.

1. `CRITICAL`: at least one critical finding (section 5): `NO_ENVIRONMENT_CANDIDATE`,
   `NO_REQUIREMENT_CANDIDATE`, or `KNOWN_VULNERABILITY` for the requirement candidate. A vulnerability of
   another version is not a finding, and `UNKNOWN` is not read as "none".
2. `STANDARD`: everything else.

Within each priority: packages with a score, highest first, then packages without one. Ties are broken by
the normalized package name. The output keeps the raw values, normalized scores and findings next to the
Risk Score.

Why (stage 8): see NOTES.md for the experiment. The arithmetic mean gave the same ranking of the 40 packages
but lets good results hide one extreme signal; the maximum ignores the other signals; weights other than equal
would need data on real failures, which we do not have.

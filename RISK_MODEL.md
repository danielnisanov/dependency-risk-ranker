# Risk model

What we measure, how each signal is normalized, how the normalized signals become a Risk Score and a
Treatment Priority, and how recommendations are chosen.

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
identically. The set is kept small and explainable.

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

Shown separately from the score. They set the Treatment Priority (section 12) and never change the score.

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
| Yanked Ratio (scored in an early version) | 79% of the baseline is zero, so any yanked release scores above 79%. It behaves like the yanked count (Spearman 0.99) and goes with activity: packages with a yanked release are younger (median 29 against 121 days). `numpy`, `pydantic` and `sqlalchemy` would score above 80%. Kept as context. |
| Open version requirement | All 40 packages have no upper bound, and the baseline has no requirements. Used for recommendations only. |

## 9. Baseline facts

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
- Environment Lag is positive for 24 packages (0.5%): 14 because newer releases exclude Python 3.12, 10 because
  newer wheels need a glibc newer than 2.28. Lagged packages are active (median age 30 days).
- Project Release Age discriminates well (median 79 days, P90 1,454, P99 3,642).
- Half of the sdist-only packages are older than four years (8% of wheel packages). Other overlaps between
  signals are negligible (|rho| at most 0.22).

## 10. Known limits

- Metadata compatibility does not prove that a package installs or works. `enum34` and `pathlib` look
  compatible because they declare no limit.
- `typing` 3.7.4.3 is declared compatible although the latest release excludes Python 3.12.
- With target 3.12.0, a package that requires 3.12.1 or newer is excluded.
- The plain `linux_x86_64` wheel tag states no glibc version, so accepting it does not guarantee glibc 2.28
  compatibility. No such wheel appeared in the spike data.
- A snapshot can be `PARTIAL`. Its coverage, failures and packages that were never attempted are recorded, without
  a minimum coverage. The report shows the coverage and the packages that were not collected.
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
- PyPI lists the `releases` key as deprecated. The `/pypi/<name>/json` endpoint still returns it, and we depend on it.

## 11. Normalization

**Strict empirical percentile**: the share of the baseline that is strictly better than the package.

| Signal | Score of a package with value x |
|---|---|
| Environment Lag, Project Release Age | baseline values strictly lower than x / valid baseline values |
| Distribution Status | baseline packages in a strictly better category / valid baseline packages. `COMPATIBLE_WHEEL` 0, `SDIST_ONLY` 0.952, `NO_CANDIDATE` 0.997 on the current baseline. |

- Scores are from 0 to 1. Equal values get equal scores; the lowest value, usually 0, scores 0. A value above
  every baseline value scores 1; the highest baseline value itself scores just below 1.
- A missing value stays N/A and is never replaced by 0. A package that was not collected or extracted gets no
  score. Lag is N/A when there is no candidate or the candidate is uncertain (section 3). Without a candidate,
  Distribution Status and a critical finding already show it; an uncertain candidate leaves the package
  without a Risk Score (section 12).
- The population is the collected baseline only: 4,986 lag values, 4,999 ages and 4,999 statuses on the current
  snapshot. The packages of a requirements file are placed against it and never change it.
- Stored in `statistics.json` as sorted values and category counts, with the checksum of the signals it was
  built from and the method version.

Why this method: it reads directly ("older than 99.8% of the baseline"), is bounded, and handles ties without
favouring them. The mid-rank percentile was rejected because it gives the most common, zero-lag value a large
score (Lag 0 would score 0.498). Rarity, `-ln` of the share at least as bad, keeps extremes apart but has no
fixed scale.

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

Why: the maximum ignores the other signals and cannot show risk factors adding up; weights other than equal
would need data on real failures, which we do not have. The arithmetic mean `(L + A + D) / 3` was compared
with RMS in an experiment:

- The ranking of the 40 is identical (Spearman 1.0), because 37 of them have only one non-zero score. RMS
  raises single-signal packages by about 1.73 times (`pathlib` 33 to 58).
- On the baseline (4,986 packages) Spearman is 0.99999 and the top 100 are identical. The largest move is 155
  places: young sdist-only packages fall below old wheel packages under RMS.
- The mean lets good results hide one extreme signal, which RMS does not. Statistical extremeness is still not
  proof of real risk, so the raw values are always shown next to the score.

## 13. Recommendations

One recommendation for each of the 10 highest ranked packages of any requirements file. The rank decides which
packages get one; the reasons behind the score decide the action. Scores and ranks never change. A small set of
reliable rules is preferred over broad coverage: when the evidence is not strong enough, the answer is Review.

**Sources.** PyPI JSON metadata only: structured fields of the snapshot, and literal statements in each
package's `summary` and `description`, kept in `recommendation_metadata.json.gz`. No manual table of
alternatives, no AI, no semantic search. A similar name, description or topic is never evidence.

**Why these sources.** No package declares in structured form what it replaces: `Obsoletes-Dist` and
`Provides-Dist` never appear in the JSON responses. Literal statements are the only metadata that names an
alternative, and they are rare: the strict standard-library phrases match exactly 4 of 4,999 baseline packages,
all genuine (`futures`, `mock`, `pathlib`, `typing`). The phrases were chosen after reading these texts, so their
recall on other packages is unknown. For `pycrypto`, the only statement naming a replacement comes from a third
party (`urllib3-future`).

**Actions.** Upgrade, Pin, Remove, Replace, Review, Do nothing. Review means a problem or an uncertainty without a
sufficient fix. Do nothing means no evidence justifies a change. Remove and Replace always need a check of
imports and usage; nothing is changed automatically. The basic actions are Upgrade, Pin, Replace and Do nothing.
Remove and Review are added because the metadata often supports neither a version change nor an unreserved
replacement, and a concrete "Migrate to unittest.mock" or "Evaluate replacing with X" is more useful and more
honest than forcing one of the four.

**Output.** Each result has a short `recommendation` that says what to do (for example "Migrate to
unittest.mock", "Evaluate replacing with pycryptodome", "Retain for now"), and an `explanation` of two or three
sentences: the evidence, then what the system could not verify. Everything the system can check from the
metadata (compatibility, risk, vulnerabilities, alternatives) is stated as a result; the user is asked only for
checks that need the application itself: imports, behaviour and API compatibility. Details stay in the
structured fields: signals and their shares, versions, `vulnerability_status` (`REPORTED`, `NONE_REPORTED` or
`UNKNOWN`) with the reported identifiers, evidence and evaluated alternatives. `NONE_REPORTED` is never
presented as safe. An Upgrade or Pin to a pre-release says that it is not a stable version and needs extra
consideration.

**Order of decisions** (first match wins):

1. **Critical findings.**
   - `KNOWN_VULNERABILITY`: Upgrade to the lowest release newer than RC that every report lists explicitly in
     `fixed_in` (compared as versions) and that is usable on the target. A later version is never assumed to be
     fixed, and the fix is never called safe. Else Remove (standard library, step 2 rule), else Replace with a
     recommended alternative, else Review.
   - `NO_ENVIRONMENT_CANDIDATE`: Remove, Replace or Review, as above.
   - `NO_REQUIREMENT_CANDIDATE`: Remove if the step 2 rule holds; else Pin to EC with a note that a functional
     check is needed; Review if EC is the vulnerable version.
   - With several critical findings, the action names the one it addresses and lists the others as remaining.
2. **A redundant dependency.** Remove, if the package says it is part of the standard library and the statement
   gives a Python version not newer than the target. The target is the module the statement names, for example
   `unittest.mock`. Without a version, Review.
3. **A version change with a concrete benefit.** Upgrade to EC if the requirement holds a version without a
   compatible wheel and EC has one, and EC is not vulnerable. A newer EC alone is not a benefit. Lag alone never
   leads to Pin, because pip already skips releases that do not fit the target.
4. **A replacement on reliable evidence.** Replace with a recommended alternative.
5. **Review or Do nothing.** Review if a problem remains: no Risk Score, a statement that the project is not
   maintained, a standard-library statement without a fitting version, a backport, Environment Lag (with the
   latest release's Python bound when every file states one), sdist only, or an alternative to review.
   Otherwise Do nothing ("Retain for now"), with the compatible metadata, the age and its place in the baseline,
   and the note that runtime compatibility has not been verified. No age thresholds.

**Statements a package makes about itself** count only if the last reference before the phrase, in the same
clause, is the package itself: its name, "it", "we", or "this/the/our ... package/project/library/module".
A clause ends at `,`, `;` or `:` followed by a space (not the colon of a URL).

| Statement | Rule |
|---|---|
| Standard library | "now part of the standard library", "already included in the standard library" or "lives in the stdlib" |
| Not maintained | "no longer maintained", "not maintained anymore", "unmaintained" or "deprecated", about the project, not a method or a feature |
| Backport | "backport" in the summary only; leads to Review, never Remove |

**Evidence for alternatives**, strongest first:

| Type | Rule |
|---|---|
| `ORIGINAL_PUBLISHER` | The original's text links to `pypi.org/project/<name>` (or `/pypi/<name>`) in a sentence with "instead", "superseded by", "replaced by" or "successor", without a negation |
| `ALTERNATIVE_PUBLISHER` | A package says it is a replacement for, or successor to, the original |
| `THIRD_PARTY` | Another package says so about a third package |
| `FORK` | Someone says a package is a fork of the original; a fork does not promise compatibility |

The original's name must stand alone (`pathlib.Path` and `pathlib2` do not match `pathlib`). A negated clause
("Gadget is not a replacement for Widget") is ignored. The alternative is the last collected package named in
the clause before the phrase, or the describing package for a self-reference ("Unlike requests, our package is
a replacement for Widget" is about the describing package). If neither is found, the statement is ignored.

**Alternatives** are scored with the same model and baseline, which they never join, and compared by Treatment
Priority first, as in the ranking:

| Original | Alternative | Result |
|---|---|---|
| Critical | Standard | Preferable |
| Standard | Standard | Preferable only with a strictly lower Risk Score |
| any | Critical | Not preferable; if both are critical, the critical risk remains |

A preferable alternative is `RECOMMENDED` with `ORIGINAL_PUBLISHER` or `ALTERNATIVE_PUBLISHER` evidence, and
`TO_REVIEW` with only `THIRD_PARTY` or `FORK` evidence. An alternative not in the snapshot, or without a
comparable score, is `TO_REVIEW`. One not usable on the target is `NOT_PREFERABLE`. Every alternative is shown
with its summary, evidence (source and text), score, signals, findings, vulnerability status, target
compatibility and a short reason.

**Limits.** Installed versions and code usage are unknown. Statements are self-declared; functional
compatibility is never verified. Only literal phrases are found, so other wording is missed. Vulnerability data
covers the most recent release only.

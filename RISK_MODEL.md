# Risk model: signal definitions

What we measure. How signals become a score is **not decided yet**.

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

## 3. Signals intended for scoring

They never depend on the requirement, so the 40 packages and the baseline are measured identically.

| Signal | Definition | Missing or edge cases |
|---|---|---|
| Environment Compatibility Lag | `max(0, date(LER) - date(EC))`, whole days. Not negative when an older version has a later maintenance release. | N/A when EC does not exist or is uncertain. Never replaced by a maximum. |
| Distribution Status | `COMPATIBLE_WHEEL`, `SDIST_ONLY` or `NO_CANDIDATE`, based on EC, in increasing severity. Numerical contribution not decided. | N/A when an unreadable wheel might change the result, including whether a candidate exists |
| Project Release Age | `reference time - latest release date`, whole days. The latest date among all releases with files, not the date of the highest version. Includes pre-releases, yanked releases and invalid version strings. | N/A without files. A release after the reference time is an extraction failure. |
| Yanked Ratio (candidate) | yanked releases / releases with at least one distribution. Both counts are kept and cover the same releases, including pre-releases, invalid version strings and releases that do not fit the target. | N/A when the denominator is 0 |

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
- PyPI lists the `releases` key as deprecated. The assignment's endpoint still returns it, and we depend on it.

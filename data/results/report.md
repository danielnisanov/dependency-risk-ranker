# Which of my dependencies will ruin my weekend?

## Overview

- **Requirements file:** `requirements.txt` (40 packages)
- **Target environment:** CPython 3.12.0, linux x86_64, glibc 2.28
- **Snapshot:** `20261125T141721Z` (PARTIAL), reference time 2026-11-25 14:17 UTC
- **Baseline coverage:** 4,999 of 5,000 top PyPI packages (99.98%); not collected: `aaaaaaaaa` (HTTP 404)
- **Assessed:** 40 packages; Risk Score full 40, partial 0, unavailable 0
- **Critical findings:** 1 package(s)

**Needs immediate attention:**

- #1 `pycrypto`: KNOWN_VULNERABILITY: Evaluate replacing with pycryptodome

## Dependency ranking

Packages with critical findings come first, whatever their score. The Risk Score (0 to 100) compares
Lag, Age and Distribution with the baseline; a critical finding (no usable release, no release the
requirement allows, or a reported vulnerability in the required version) needs action regardless of how
the package compares. Each signal shows its raw value and, in brackets, its normalized score: the share
of baseline packages with a strictly better value (0 to 1). Values are rounded for display.

| # | Package | Requirement | Risk Score | Priority | Lag (days) | Age (days) | Distribution | Critical findings |
|---:|---|---|---:|---|---|---|---|---|
| 1 | `pycrypto` | `>=2.6` | 79.6 | CRITICAL | 0 (0.00) | 4541 (1.00) | SDIST_ONLY (0.95) | KNOWN_VULNERABILITY |
| 2 | `typing` | any | 96.4 | STANDARD | 291 (1.00) | 2033 (0.94) | SDIST_ONLY (0.95) | none |
| 3 | `futures` | any | 95.2 | STANDARD | 2450 (1.00) | 1485 (0.90) | SDIST_ONLY (0.95) | none |
| 4 | `pathlib` | any | 57.6 | STANDARD | 0 (0.00) | 4465 (1.00) | COMPATIBLE_WHEEL (0.00) | none |
| 5 | `nose` | any | 57.5 | STANDARD | 0 (0.00) | 4194 (1.00) | COMPATIBLE_WHEEL (0.00) | none |
| 6 | `enum34` | any | 55.6 | STANDARD | 0 (0.00) | 2450 (0.96) | COMPATIBLE_WHEEL (0.00) | none |
| 7 | `six` | any | 46.2 | STANDARD | 0 (0.00) | 720 (0.80) | COMPATIBLE_WHEEL (0.00) | none |
| 8 | `mock` | `>=4.0` | 45.3 | STANDARD | 0 (0.00) | 632 (0.78) | COMPATIBLE_WHEEL (0.00) | none |
| 9 | `jinja2` | `>=3.0` | 45.2 | STANDARD | 0 (0.00) | 629 (0.78) | COMPATIBLE_WHEEL (0.00) | none |
| 10 | `retrying` | `>=1.3` | 42.8 | STANDARD | 0 (0.00) | 479 (0.74) | COMPATIBLE_WHEEL (0.00) | none |
| 11 | `arrow` | `>=1.0` | 41.3 | STANDARD | 0 (0.00) | 402 (0.72) | COMPATIBLE_WHEEL (0.00) | none |
| 12 | `flask` | `>=2.0` | 38.3 | STANDARD | 0 (0.00) | 279 (0.66) | COMPATIBLE_WHEEL (0.00) | none |
| 13 | `requests` | `>=2.25` | 35.3 | STANDARD | 0 (0.00) | 194 (0.61) | COMPATIBLE_WHEEL (0.00) | none |
| 14 | `beautifulsoup4` | `>=4.10` | 34.2 | STANDARD | 0 (0.00) | 170 (0.59) | COMPATIBLE_WHEEL (0.00) | none |
| 15 | `httpx` | `>=0.23` | 29.3 | STANDARD | 0 (0.00) | 85 (0.51) | COMPATIBLE_WHEEL (0.00) | none |
| 16 | `lxml` | `>=4.6` | 29.2 | STANDARD | 0 (0.00) | 83 (0.51) | COMPATIBLE_WHEEL (0.00) | none |
| 17 | `psycopg2-binary` | `>=2.9` | 28.4 | STANDARD | 0 (0.00) | 76 (0.49) | COMPATIBLE_WHEEL (0.00) | none |
| 18 | `tqdm` | `>=4.60` | 28.3 | STANDARD | 0 (0.00) | 75 (0.49) | COMPATIBLE_WHEEL (0.00) | none |
| 19 | `pyjwt` | `>=2.0` | 26.4 | STANDARD | 0 (0.00) | 57 (0.46) | COMPATIBLE_WHEEL (0.00) | none |
| 20 | `cryptography` | `>=3.4` | 26.1 | STANDARD | 0 (0.00) | 55 (0.45) | COMPATIBLE_WHEEL (0.00) | none |
| 21 | `tenacity` | `>=8.0` | 24.7 | STANDARD | 0 (0.00) | 49 (0.43) | COMPATIBLE_WHEEL (0.00) | none |
| 22 | `aiohttp` | `>=3.8` | 23.9 | STANDARD | 0 (0.00) | 45 (0.41) | COMPATIBLE_WHEEL (0.00) | none |
| 23 | `pendulum` | `>=2.1` | 23.4 | STANDARD | 0 (0.00) | 43 (0.41) | COMPATIBLE_WHEEL (0.00) | none |
| 24 | `pillow` | `>=9.0` | 22.7 | STANDARD | 0 (0.00) | 39 (0.39) | COMPATIBLE_WHEEL (0.00) | none |
| 25 | `alembic` | `>=1.7` | 21.5 | STANDARD | 0 (0.00) | 34 (0.37) | COMPATIBLE_WHEEL (0.00) | none |
| 26 | `pytz` | any | 19.0 | STANDARD | 0 (0.00) | 27 (0.33) | COMPATIBLE_WHEEL (0.00) | none |
| 27 | `python-dateutil` | `>=2.8` | 17.6 | STANDARD | 0 (0.00) | 24 (0.31) | COMPATIBLE_WHEEL (0.00) | none |
| 28 | `marshmallow` | `>=3.14` | 16.4 | STANDARD | 0 (0.00) | 21 (0.28) | COMPATIBLE_WHEEL (0.00) | none |
| 29 | `pandas` | `>=1.3` | 15.6 | STANDARD | 0 (0.00) | 20 (0.27) | COMPATIBLE_WHEEL (0.00) | none |
| 30 | `celery` | `>=5.0` | 15.1 | STANDARD | 0 (0.00) | 19 (0.26) | COMPATIBLE_WHEEL (0.00) | none |
| 31 | `click` | `>=8.0` | 14.8 | STANDARD | 0 (0.00) | 18 (0.26) | COMPATIBLE_WHEEL (0.00) | none |
| 32 | `simplejson` | `>=3.17` | 13.1 | STANDARD | 0 (0.00) | 14 (0.23) | COMPATIBLE_WHEEL (0.00) | none |
| 33 | `loguru` | `>=0.5` | 12.6 | STANDARD | 0 (0.00) | 13 (0.22) | COMPATIBLE_WHEEL (0.00) | none |
| 34 | `gunicorn` | `>=20.0` | 11.8 | STANDARD | 0 (0.00) | 12 (0.20) | COMPATIBLE_WHEEL (0.00) | none |
| 35 | `numpy` | `>=1.21` | 10.4 | STANDARD | 0 (0.00) | 9 (0.18) | COMPATIBLE_WHEEL (0.00) | none |
| 36 | `sqlalchemy` | `>=1.4` | 9.0 | STANDARD | 0 (0.00) | 8 (0.16) | COMPATIBLE_WHEEL (0.00) | none |
| 37 | `pydantic` | `>=1.10` | 7.4 | STANDARD | 0 (0.00) | 6 (0.13) | COMPATIBLE_WHEEL (0.00) | none |
| 38 | `pyyaml` | `>=5.4` | 5.3 | STANDARD | 0 (0.00) | 4 (0.09) | COMPATIBLE_WHEEL (0.00) | none |
| 39 | `redis` | `>=4.0` | 3.7 | STANDARD | 0 (0.00) | 2 (0.06) | COMPATIBLE_WHEEL (0.00) | none |
| 40 | `boto3` | `>=1.20` | 0.0 | STANDARD | 0 (0.00) | 0 (0.00) | COMPATIBLE_WHEEL (0.00) | none |

## Top 10 recommendations

Installed versions and how the code uses each package are unknown, so every change needs a check of
imports and behaviour. Nothing is changed automatically.

### 1. `pycrypto`: Evaluate replacing with pycryptodome

Risk Score 79.6 · CRITICAL · action `REVIEW`

2 reported vulnerabilities in 2.6.1 (CVE-2013-7459, CVE-2018-6594), with no listed fix. pycryptodome has a Risk Score of 3.7 vs. 79.6, no critical findings and a compatible wheel. A third party (urllib3-future) says it can replace the package. Before switching: verify API compatibility.

- **Critical findings:** KNOWN_VULNERABILITY; open after this recommendation: KNOWN_VULNERABILITY
- **Vulnerabilities:** REPORTED: CVE-2013-7459, GHSA-cq27-v7xp-c356, PYSEC-2017-94; CVE-2018-6594, GHSA-6528-wvf6-f6qg, PYSEC-2018-97
- **Versions:** requirement `>=2.6`; usable on the target: 2.6.1; allowed by the requirement: 2.6.1; latest: 2.6.1
- **Alternative `pycryptodome`:** TO_REVIEW: it has no critical findings, unlike the original; the relation is only stated by a third party or as a fork (Risk Score 3.7, STANDARD, vulnerabilities NONE_REPORTED)
  - THIRD_PARTY (`urllib3-future`): "- [PyCryptodome](https://www.pycryptodome.org/) can act as a drop-in replacement for PyCrypto through the `Crypto` namespace, while PyCryptodomex provides an isolated `Cryptodome` namespace."
  - FORK (`pycryptodomex`): "PyCryptodome is a fork of PyCrypto."

### 2. `typing`: Remove and use the standard library

Risk Score 96.4 · STANDARD · action `REMOVE`

Part of the standard library since Python 3.5, by its own description; the target is Python 3.12. Verify that the code uses only what the standard library provides before removing the dependency.

- **Vulnerabilities:** UNKNOWN
- **Versions:** requirement `any`; usable on the target: 3.7.4.3; allowed by the requirement: 3.7.4.3; latest: 3.10.0.0
- **Own statement (standard library):** "NOTE: in Python 3.5 and later, the typing module lives in the stdlib, and installing this package has NO EFFECT, because stdlib takes higher precedence than the installation directory."

### 3. `futures`: Remove and use the standard library

Risk Score 95.2 · STANDARD · action `REMOVE`

Part of the standard library since Python 3, by its own description; the target is Python 3.12. Verify that the code uses only what the standard library provides before removing the dependency.

- **Vulnerabilities:** UNKNOWN
- **Versions:** requirement `any`; usable on the target: 3.0.5; allowed by the requirement: 3.0.5; latest: 3.4.0
- **Own statement (standard library):** "Python 3 users should not attempt to install it, since the package is already included in the standard library."
- **Own statement (backport):** "Backport of the concurrent.futures package from Python 3"

### 4. `pathlib`: Remove and use the standard library

Risk Score 57.6 · STANDARD · action `REMOVE`

Part of the standard library since Python 3.4, by its own description; the target is Python 3.12. Verify that the code uses only what the standard library provides before removing the dependency.

- **Vulnerabilities:** NONE_REPORTED
- **Versions:** requirement `any`; usable on the target: 1.0.1; allowed by the requirement: 1.0.1; latest: 1.0.1
- **Own statement (standard library):** "In Python 3.4, pathlib is now part of the standard library."
- **Own statement (unmaintained):** "**Attention:** this backport module isn't maintained anymore."
- **Alternative `pathlib2`:** RECOMMENDED: lower Risk Score (53.3 against 57.6) (Risk Score 53.3, STANDARD, vulnerabilities NONE_REPORTED)
  - ORIGINAL_PUBLISHER (`pathlib`): "If you want to report issues or contribute patches, please consider the `pathlib2 <https://pypi.python.org/pypi/pathlib2/>`_ project instead."

### 5. `nose`: Retain for now

Risk Score 57.5 · STANDARD · action `DO_NOTHING`

Compatible distribution metadata, but no release in 4194 days, older than 99.5% of the baseline. No metadata evidence supports a specific replacement or version change. Runtime compatibility has not been verified.

- **Vulnerabilities:** NONE_REPORTED
- **Versions:** requirement `any`; usable on the target: 1.3.7; allowed by the requirement: 1.3.7; latest: 1.3.7

### 6. `enum34`: Review dependency necessity

Risk Score 55.6 · STANDARD · action `REVIEW`

A backport of Python 3.4 functionality, by its summary, so it may be redundant on Python 3.12. Check whether the code relies on package-specific behaviour.

- **Vulnerabilities:** NONE_REPORTED
- **Versions:** requirement `any`; usable on the target: 1.1.10; allowed by the requirement: 1.1.10; latest: 1.1.10
- **Own statement (backport):** "Python 3.4 Enum backported to 3.3, 3.2, 3.1, 2.7, 2.6, 2.5, and 2.4"

### 7. `six`: Retain for now

Risk Score 46.2 · STANDARD · action `DO_NOTHING`

Compatible distribution metadata, but no release in 720 days, older than 79.9% of the baseline. No metadata evidence supports a specific replacement or version change. Runtime compatibility has not been verified.

- **Vulnerabilities:** NONE_REPORTED
- **Versions:** requirement `any`; usable on the target: 1.17.0; allowed by the requirement: 1.17.0; latest: 1.17.0

### 8. `mock`: Migrate to unittest.mock

Risk Score 45.3 · STANDARD · action `REMOVE`

Part of the standard library since Python 3.3, by its own description; the target is Python 3.12. Update imports to unittest.mock and verify the functionality the code uses before removing the dependency.

- **Vulnerabilities:** NONE_REPORTED
- **Versions:** requirement `>=4.0`; usable on the target: 5.2.0; allowed by the requirement: 5.2.0; latest: 5.2.0
- **Own statement (standard library):** "mock is now part of the Python standard library, available as `unittest.mock <https://docs.python.org/dev/library/unittest.mock.html>`_ in Python 3.3 onwards."
- **Own statement (backport):** "Rolling backport of unittest.mock for all Pythons"

### 9. `jinja2`: Retain for now

Risk Score 45.2 · STANDARD · action `DO_NOTHING`

Compatible distribution metadata, but no release in 629 days, older than 78.3% of the baseline. No metadata evidence supports a specific replacement or version change. Runtime compatibility has not been verified.

- **Vulnerabilities:** NONE_REPORTED
- **Versions:** requirement `>=3.0`; usable on the target: 3.1.6; allowed by the requirement: 3.1.6; latest: 3.1.6

### 10. `retrying`: Retain for now

Risk Score 42.8 · STANDARD · action `DO_NOTHING`

Compatible distribution metadata, but no release in 479 days, older than 74.0% of the baseline. No metadata evidence supports a specific replacement or version change. Runtime compatibility has not been verified.

- **Vulnerabilities:** NONE_REPORTED
- **Versions:** requirement `>=1.3`; usable on the target: 1.4.2; allowed by the requirement: 1.4.2; latest: 1.4.2

## Methodology and limitations

- **Relative score.** Each signal is normalized against the same signal of the baseline (the top PyPI
  packages in the snapshot): the share of baseline packages strictly better. The Risk Score is 100 x
  the root mean square of the three normalized signals, with equal weights. No absolute thresholds.
- **Signals.** Environment Lag: days between the latest eligible release and the newest release usable
  on the target. Project Release Age: days from the latest release to the snapshot's reference time.
  Distribution Status: whether the newest usable release has a compatible wheel, only a source
  distribution, or no usable release exists.
- **Score and findings are separate.** Critical findings never change the score; they set the Treatment
  Priority, which orders the ranking first.
- **Limits.** PyPI JSON metadata only. Compatibility is judged from metadata (wheel tags and
  `requires_python`); runtime and API compatibility are not verified. Vulnerability data covers only the
  most recent release; "none reported" is not proof of safety, and `UNKNOWN` means the data describes
  another version. Alternatives come only from literal statements in package descriptions.
- **Lag and Distribution are nearly binary** after normalization: one day of lag, or a source-only
  release, already places a package near the top of the baseline. Lag also depends on the target glibc,
  because some newer wheels need a newer glibc.

Full definitions: `RISK_MODEL.md`.

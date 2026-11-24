"""Real PyPI metadata from the exploration spike (2026-11-24), reduced to the fields we read.

`futures`, `pathlib`, `pycrypto` and `typing` keep every release. The others keep only the releases
a test needs, so their counts are not meaningful.
"""

import json
from pathlib import Path

import pytest
from packaging.requirements import Requirement

from conftest import REFERENCE
from dependency_risk.signals import extract

ROOT = Path(__file__).parent.parent
PACKAGES = json.loads(
    (Path(__file__).parent / "fixtures" / "spike_packages.json").read_text(encoding="utf-8")
)
SPECIFIERS = {
    requirement.name: requirement.specifier
    for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
    if line.strip() and not line.startswith("#")
    for requirement in [Requirement(line)]
}


@pytest.fixture(scope="module")
def signals(target):
    return {
        name: extract(name, data, target, REFERENCE, SPECIFIERS[name])
        for name, data in PACKAGES.items()
    }


@pytest.mark.parametrize(
    "name, ler, candidate, status, lag",
    [
        ("aiohttp", "3.14.5", "3.14.5", "COMPATIBLE_WHEEL", 0),
        ("cryptography", "50.0.2", "50.0.2", "COMPATIBLE_WHEEL", 0),
        ("enum34", "1.1.10", "1.1.10", "COMPATIBLE_WHEEL", 0),
        ("futures", "3.4.0", "3.0.5", "SDIST_ONLY", 2450),
        ("numpy", "2.5.5", "2.5.5", "COMPATIBLE_WHEEL", 0),
        ("pathlib", "1.0.1", "1.0.1", "COMPATIBLE_WHEEL", 0),
        ("pillow", "13.0.0", "13.0.0", "COMPATIBLE_WHEEL", 0),
        ("pycrypto", "2.6.1", "2.6.1", "SDIST_ONLY", 0),
        ("pytz", "2026.6", "2026.6", "COMPATIBLE_WHEEL", 0),
        ("typing", "3.10.0.0", "3.7.4.3", "SDIST_ONLY", 291),
    ],
)
def test_candidates(signals, name, ler, candidate, status, lag):
    s = signals[name]
    assert s.status.value == "OK"
    assert s.latest_eligible_release == ler
    assert s.environment_candidate == s.requirement_candidate == candidate
    assert s.distribution_status.value == status
    assert s.environment_lag_days == lag


def test_futures_rejections(signals):
    assert {r.version: [x.value for x in r.reasons] for r in signals["futures"].rejected_releases} == {
        "3.4.0": ["PYTHON_EXCLUDED"],
        "3.3.0": ["PYTHON_EXCLUDED"],
        "3.2.0": ["PYTHON_EXCLUDED"],
        "3.1.1.post1": ["PYTHON_EXCLUDED"],
        "3.1.1": ["YANKED"],
        "3.1.0": ["YANKED"],
    }


def test_aiohttp_pre_releases_are_explained(signals):
    assert {r.version: [x.value for x in r.reasons] for r in signals["aiohttp"].rejected_releases} == {
        "4.0.0a1": ["PRE_RELEASE", "YANKED"],
        "4.0.0a0": ["PRE_RELEASE", "YANKED"],
    }


def test_pathlib_age_ignores_the_wheel_added_in_2022(signals):
    assert signals["pathlib"].project_release_age_days > 12 * 365


def test_futures_yanked_counts(signals):
    s = signals["futures"]
    assert (s.yanked_releases, s.releases_with_distributions) == (2, 24)


def test_pillow_equivalent_versions_count_once(signals):
    assert signals["pillow"].releases_with_distributions == 2
    assert signals["pillow"].issues == ["equivalent versions merged: 3.1.0.rc1, 3.1.0rc1"]


def test_pytz_invalid_version_is_reported(signals):
    assert signals["pytz"].issues == ["1 invalid version strings"]


def test_pycrypto_has_two_vulnerabilities_in_four_records(signals):
    assert len(PACKAGES["pycrypto"]["vulnerabilities"]) == 4
    assert len(signals["pycrypto"].vulnerabilities) == 2
    assert [f.value for f in signals["pycrypto"].findings] == ["KNOWN_VULNERABILITY"]


def test_vulnerabilities_are_unknown_for_older_candidates(signals):
    unknown = {n for n, s in signals.items() if s.vulnerability_status.value == "UNKNOWN"}
    assert unknown == {"futures", "typing"}


def test_python_metadata(signals):
    assert signals["enum34"].python_metadata.value == "UNSPECIFIED"
    assert signals["futures"].python_metadata.value == "UNSPECIFIED"
    assert signals["typing"].python_metadata.value == "DECLARED_COMPATIBLE"


def test_requirements_file_has_the_40_packages():
    assert len(SPECIFIERS) == 40

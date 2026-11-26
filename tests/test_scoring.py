import json
import math
import random
from pathlib import Path

import pytest

from conftest import package as metadata
from conftest import sdist, wheel
from dependency_risk import normalization, processing, scoring, snapshot
from dependency_risk.config import parse_requirements
from dependency_risk.scoring import assess, partial_score, rank, risk_score
from dependency_risk.signals import extract
from test_fetch import http_error
from test_processing import answer, made  # noqa: F401 (fixtures)
from test_snapshot import build, collect  # noqa: F401 (fixtures)

STATISTICS = normalization.build(
    [
        {"status": "OK", "environment_lag_days": lag, "project_release_age_days": age, "distribution_status": d}
        for lag, age, d in [
            (0, 0, "COMPATIBLE_WHEEL"),
            (0, 10, "COMPATIBLE_WHEEL"),
            (0, 20, "COMPATIBLE_WHEEL"),
            (5, 30, "SDIST_ONLY"),
            (None, 40, "NO_CANDIDATE"),
        ]
    ]
)


def signals(name="pkg", status="OK", lag=0, age=10, distribution="COMPATIBLE_WHEEL", findings=(), **more):
    return {
        "name": name,
        "status": status,
        "failure": None,
        "environment_lag_days": lag,
        "project_release_age_days": age,
        "distribution_status": distribution,
        "environment_candidate_uncertain": False,
        "findings": list(findings),
        **more,
    }


class TestRiskScore:
    @pytest.mark.parametrize(
        "values, expected",
        [
            ((0, 0, 0), 0.0),
            ((1, 1, 1), 100.0),
            ((1, 0, 0), 100 / math.sqrt(3)),
            ((0.5, 0.5, 0.5), 50.0),
            ((0.9, 0.9, 0), 100 * math.sqrt(1.62 / 3)),
            ((0.3, 0.4, 0.0), 100 * math.sqrt(0.25 / 3)),
        ],
    )
    def test_root_mean_square(self, values, expected):
        assert risk_score(*values) == pytest.approx(expected, abs=1e-12)

    def test_one_extreme_signal_outranks_three_moderate_ones(self):
        assert risk_score(1, 0, 0) > risk_score(0.5, 0.5, 0.5)

    def test_equal_weights(self):
        assert risk_score(0.9, 0.1, 0.2) == risk_score(0.1, 0.2, 0.9) == risk_score(0.2, 0.9, 0.1)

    def test_monotonic_in_every_signal(self):
        rng = random.Random(7)
        for _ in range(500):
            values = [rng.random() for _ in range(3)]
            i = rng.randrange(3)
            higher = list(values)
            higher[i] = min(1.0, values[i] + rng.random() * (1 - values[i]))
            assert risk_score(*higher) >= risk_score(*values)

    def test_never_below_the_mean_and_within_0_to_100(self):
        rng = random.Random(3)
        for _ in range(500):
            values = [rng.random() for _ in range(3)]
            assert 100 * sum(values) / 3 <= risk_score(*values) + 1e-12 <= 100 + 1e-12

    def test_a_missing_value_is_not_zero(self):
        assert risk_score(None, 0.5, 0.5) is None

    def test_partial(self):
        assert partial_score(0.6, 0.8) == pytest.approx(100 * math.sqrt(0.5))


class TestCoverage:
    def test_full(self):
        result = assess(signals(lag=5, age=30, distribution="SDIST_ONLY"), STATISTICS)
        assert result["score_coverage"] == "FULL" and result["signals_used"] == "3/3"
        assert result["risk_score"] == risk_score(0.75, 0.6, 0.6)
        assert result["normalized"] == {
            "environment_lag_days": 0.75,
            "project_release_age_days": 0.6,
            "distribution_status": 0.6,
        }
        assert result["raw"] == {
            "environment_lag_days": 5,
            "project_release_age_days": 30,
            "distribution_status": "SDIST_ONLY",
        }

    def test_partial_without_a_verified_environment_candidate(self):
        result = assess(
            signals(lag=None, age=40, distribution="NO_CANDIDATE", findings=["NO_ENVIRONMENT_CANDIDATE"]),
            STATISTICS,
        )
        assert result["score_coverage"] == "PARTIAL" and result["signals_used"] == "2/3"
        assert result["risk_score"] == partial_score(0.8, 0.8)
        assert result["normalized"]["environment_lag_days"] is None

    def test_no_score_when_the_missing_candidate_is_uncertain(self):
        result = assess(
            signals(lag=None, distribution=None, environment_candidate_uncertain=True), STATISTICS
        )
        assert (result["risk_score"], result["score_coverage"]) == (None, "UNAVAILABLE")
        assert "environment_lag_days" in result["unavailable_reason"]

    def test_an_uncertain_candidate_never_gives_a_partial_score(self):
        """The extraction leaves the status N/A in this case; the rule must not rely on that alone."""
        uncertain = signals(lag=None, age=40, distribution="NO_CANDIDATE", environment_candidate_uncertain=True)
        assert assess(uncertain, STATISTICS)["score_coverage"] == "UNAVAILABLE"

    def test_no_partial_score_without_a_normalized_distribution(self):
        """NO_CANDIDATE, but no baseline statuses to place it against."""
        empty = {**STATISTICS, "distribution_status": {"valid": 0, "missing": 0, "counts": dict.fromkeys(normalization.STATUS_ORDER, 0)}}
        result = assess(signals(lag=None, age=40, distribution="NO_CANDIDATE"), empty)
        assert (result["risk_score"], result["score_coverage"]) == (None, "UNAVAILABLE")
        assert "distribution_status" in result["unavailable_reason"]

    def test_no_partial_score_for_a_lag_missing_for_another_reason(self):
        result = assess(signals(lag=None, distribution="COMPATIBLE_WHEEL"), STATISTICS)
        assert result["score_coverage"] == "UNAVAILABLE"

    @pytest.mark.parametrize("status", ["COLLECTION_FAILED", "EXTRACTION_FAILED"])
    def test_no_score_for_failed_packages(self, status):
        result = assess(signals(status=status, failure="HTTP 404", lag=None, age=None, distribution=None), STATISTICS)
        assert (result["risk_score"], result["score_coverage"]) == (None, "UNAVAILABLE")
        assert result["unavailable_reason"] == f"{status}: HTTP 404"

    def test_critical_findings_are_the_three_approved_ones(self):
        assert scoring.CRITICAL_FINDINGS == (
            "NO_ENVIRONMENT_CANDIDATE",
            "NO_REQUIREMENT_CANDIDATE",
            "KNOWN_VULNERABILITY",
        )

    def test_another_finding_does_not_make_a_package_critical(self):
        assert assess(signals(findings=["SOME_FUTURE_INFORMATION"]), STATISTICS)["priority"] == "STANDARD"

    def test_findings_do_not_change_the_score(self):
        plain = assess(signals(age=30), STATISTICS)
        flagged = assess(signals(age=30, findings=["KNOWN_VULNERABILITY"]), STATISTICS)
        assert plain["risk_score"] == flagged["risk_score"]
        assert (plain["priority"], flagged["priority"]) == ("STANDARD", "CRITICAL")


class TestRanking:
    def test_priority_then_score_then_name(self):
        ranked = rank(
            assess(s, STATISTICS)
            for s in [
                signals("low-critical", age=0, findings=["KNOWN_VULNERABILITY"]),
                signals("high", lag=5, age=40),
                signals("b-tie", age=20),
                signals("a-tie", age=20),
                signals("failed-critical", status="COLLECTION_FAILED", lag=None, age=None, distribution=None, findings=["NO_REQUIREMENT_CANDIDATE"]),
                signals("failed", status="COLLECTION_FAILED", lag=None, age=None, distribution=None),
                signals("partial", lag=None, age=0, distribution="NO_CANDIDATE", findings=["NO_ENVIRONMENT_CANDIDATE"]),
            ]
        )
        assert [(r["rank"], r["name"]) for r in ranked] == [
            (1, "partial"),
            (2, "low-critical"),
            (3, "failed-critical"),
            (4, "high"),
            (5, "a-tie"),
            (6, "b-tie"),
            (7, "failed"),
        ]

    def test_every_package_is_kept_and_order_does_not_matter(self):
        items = [assess(signals(f"p{i}", age=i % 4 * 10), STATISTICS) for i in range(12)]
        shuffled = list(items)
        random.Random(5).shuffle(shuffled)
        assert json.dumps(rank(items)) == json.dumps(rank(shuffled))
        assert len(rank(items)) == 12


class TestWithRealExtraction:
    """Findings come from the extraction, which applies the vulnerability scope to RC."""

    RECORD = {"id": "PYSEC-1", "aliases": ["CVE-1"], "withdrawn": None}

    def assessed(self, target, releases, specifier, **overrides):
        from packaging.specifiers import SpecifierSet

        from conftest import REFERENCE

        data = metadata(releases, **overrides)
        return assess(extract("pkg", data, target, REFERENCE, SpecifierSet(specifier)), STATISTICS)

    def test_vulnerability_of_the_requirement_candidate_is_critical(self, target):
        result = self.assessed(target, {"1.0": [wheel()]}, "", vulnerabilities=[self.RECORD])
        assert result["findings"] == ["KNOWN_VULNERABILITY"] and result["priority"] == "CRITICAL"

    def test_vulnerability_of_another_version_is_not_critical_and_not_absent(self, target):
        releases = {"1.0": [wheel()], "2.0": [wheel()]}
        result = self.assessed(target, releases, "<2", version="2.0", vulnerabilities=[self.RECORD])
        assert result["findings"] == [] and result["priority"] == "STANDARD"
        assert result["vulnerability_status"] == "UNKNOWN"

    def test_no_requirement_candidate_while_an_environment_candidate_exists(self, target):
        result = self.assessed(target, {"1.0": [wheel()]}, ">=2")
        assert result["findings"] == ["NO_REQUIREMENT_CANDIDATE"] and result["priority"] == "CRITICAL"
        assert result["score_coverage"] == "FULL"  # the score uses EC, which exists

    def test_verified_missing_candidate_gives_a_partial_score(self, target):
        result = self.assessed(target, {"1.0": [wheel(requires_python="<3")]}, "")
        assert result["score_coverage"] == "PARTIAL"
        assert result["findings"] == ["NO_ENVIRONMENT_CANDIDATE"]

    def test_uncertain_missing_candidate_gives_no_score(self, target):
        result = self.assessed(target, {"1.0": [wheel(filename="pkg.whl")]}, "")
        assert result["score_coverage"] == "UNAVAILABLE"
        assert result["findings"] == []


def test_any_requirements_file(made, target):  # noqa: F811
    data, directory = made()
    processing.process(data, target, directory, report=lambda line: None)
    first = scoring.assess_requirements(data, target, directory, parse_requirements("gamma\nalpha\n"))
    second = scoring.assess_requirements(data, target, directory, parse_requirements("beta>=1\nunknown\n"))
    assert [r["name"] for r in first] == ["gamma", "alpha"]  # gamma has no candidate: critical
    assert first[0]["score_coverage"] == "PARTIAL"
    assert [r["name"] for r in second] == ["beta", "unknown"]
    assert second[1]["score_coverage"] == "UNAVAILABLE"
    assert second[1]["unavailable_reason"] == "COLLECTION_FAILED: not in the snapshot"


def test_assessment_needs_valid_statistics(made, target):  # noqa: F811
    data, directory = made()
    with pytest.raises(processing.ProcessedError):
        scoring.assess_requirements(data, target, directory, parse_requirements("alpha"))

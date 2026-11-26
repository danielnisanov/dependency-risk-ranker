import json
import random

import pytest

from dependency_risk import normalization
from dependency_risk.normalization import build, percentile, scores, status_percentile
from dependency_risk.signals import DistributionStatus

VALUES = [0, 0, 0, 5, 5, 10, 20, 40]  # sorted, n = 8
COUNTS = {"COMPATIBLE_WHEEL": 90, "SDIST_ONLY": 8, "NO_CANDIDATE": 2}


def package(status="OK", lag=0, age=10, distribution="COMPATIBLE_WHEEL"):
    return {
        "status": status,
        "environment_lag_days": lag,
        "project_release_age_days": age,
        "distribution_status": distribution,
        "yanked_ratio": 0.5,
    }


class TestPercentile:
    @pytest.mark.parametrize(
        "value, expected",
        [
            (0, 0 / 8),  # the most common value, tied three times
            (3, 3 / 8),
            (5, 3 / 8),  # ties share one score
            (6, 5 / 8),
            (10, 5 / 8),
            (40, 7 / 8),  # the highest baseline value is not 1
            (41, 8 / 8),  # above everything
            (-1, 0 / 8),  # below everything
        ],
    )
    def test_share_strictly_lower(self, value, expected):
        assert percentile(value, VALUES) == expected

    def test_missing_value(self):
        assert percentile(None, VALUES) is None

    def test_empty_population(self):
        assert percentile(5, []) is None

    def test_one_value(self):
        assert [percentile(v, [7]) for v in (6, 7, 8)] == [0.0, 0.0, 1.0]

    def test_floats(self):
        assert percentile(0.25, [0.0, 0.1, 0.25, 0.5]) == 0.5


class TestStatusPercentile:
    @pytest.mark.parametrize(
        "status, expected",
        [("COMPATIBLE_WHEEL", 0.0), ("SDIST_ONLY", 0.90), ("NO_CANDIDATE", 0.98)],
    )
    def test_share_in_better_categories(self, status, expected):
        assert status_percentile(status, COUNTS) == pytest.approx(expected)

    def test_missing_status(self):
        assert status_percentile(None, COUNTS) is None

    def test_empty_population(self):
        assert status_percentile("SDIST_ONLY", dict.fromkeys(COUNTS, 0)) is None

    def test_unknown_status(self):
        with pytest.raises(ValueError):
            status_percentile("SOMETHING", COUNTS)

    def test_severity_order_is_explicit(self):
        assert normalization.STATUS_ORDER == ("COMPATIBLE_WHEEL", "SDIST_ONLY", "NO_CANDIDATE")
        assert set(normalization.STATUS_ORDER) == {s.value for s in DistributionStatus}

    def test_worse_categories_score_higher(self):
        found = [status_percentile(s, COUNTS) for s in normalization.STATUS_ORDER]
        assert found == sorted(found) and len(set(found)) == 3


class TestBuild:
    PACKAGES = [
        package(lag=5, age=30),
        package(lag=0, age=10, distribution="SDIST_ONLY"),
        package(lag=None, age=7, distribution="NO_CANDIDATE"),
        package(status="COLLECTION_FAILED", lag=None, age=None, distribution=None),
    ]

    def test_sorted_values_counts_and_missing(self):
        assert build(self.PACKAGES) == {
            "environment_lag_days": {"valid": 2, "missing": 2, "values": [0, 5]},
            "project_release_age_days": {"valid": 3, "missing": 1, "values": [7, 10, 30]},
            "distribution_status": {
                "valid": 3,
                "missing": 1,
                "counts": {"COMPATIBLE_WHEEL": 1, "SDIST_ONLY": 1, "NO_CANDIDATE": 1},
            },
        }

    def test_only_collected_packages_count(self):
        failed = package(status="EXTRACTION_FAILED", lag=99, age=99)
        assert build([*self.PACKAGES, failed])["project_release_age_days"]["values"] == [7, 10, 30]

    def test_yanked_ratio_is_not_scored(self):
        assert "yanked_ratio" not in build(self.PACKAGES)
        assert set(normalization.SCORED_SIGNALS) == set(build(self.PACKAGES))

    def test_order_of_input_does_not_matter(self):
        shuffled = list(self.PACKAGES)
        random.Random(1).shuffle(shuffled)
        assert json.dumps(build(shuffled)) == json.dumps(build(self.PACKAGES))

    def test_empty_baseline(self):
        statistics = build([])
        assert statistics["environment_lag_days"] == {"valid": 0, "missing": 0, "values": []}
        assert scores(package(lag=3), statistics) == dict.fromkeys(normalization.SCORED_SIGNALS)

    def test_unknown_status(self):
        with pytest.raises(ValueError):
            build([package(distribution="SOMETHING")])


class TestScores:
    STATISTICS = build(
        [package(lag=lag, age=age) for lag, age in [(0, 1), (0, 2), (0, 3), (10, 4)]]
        + [package(lag=0, age=5, distribution="SDIST_ONLY")]
    )

    def test_raw_values_are_placed(self):
        assert scores(package(lag=10, age=4, distribution="SDIST_ONLY"), self.STATISTICS) == {
            "environment_lag_days": 4 / 5,
            "project_release_age_days": 3 / 5,
            "distribution_status": 4 / 5,
        }

    def test_a_missing_value_stays_missing(self):
        result = scores(package(lag=None, distribution="NO_CANDIDATE"), self.STATISTICS)
        assert result["environment_lag_days"] is None
        assert result["distribution_status"] == 1.0

    @pytest.mark.parametrize("status", ["COLLECTION_FAILED", "EXTRACTION_FAILED"])
    def test_no_score_without_valid_data(self, status):
        assert scores(package(status=status, lag=99, age=99), self.STATISTICS) == dict.fromkeys(
            normalization.SCORED_SIGNALS
        )

    def test_scores_are_between_0_and_1(self):
        for lag in (-5, 0, 3, 10, 999):
            for age in (0, 3, 9999):
                assert all(0 <= s <= 1 for s in scores(package(lag=lag, age=age), self.STATISTICS).values())

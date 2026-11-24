import json
from datetime import datetime

import pytest
from packaging.specifiers import SpecifierSet

from conftest import REFERENCE, package, sdist, wheel
from dependency_risk.signals import collection_failed, extract

TOO_OLD = "<3"


@pytest.fixture
def run(target):
    def _run(metadata, specifier=None):
        spec = None if specifier is None else SpecifierSet(specifier)
        return extract("pkg", metadata, target, REFERENCE, spec)

    return _run


class TestEnvironmentLag:
    def test_days_between_latest_and_candidate(self, run):
        releases = {
            "1.0": [wheel(date="2025-01-01")],
            "2.0": [wheel(date="2025-01-31", requires_python=TOO_OLD)],
        }
        assert run(package(releases)).environment_lag_days == 30

    def test_zero_when_they_are_the_same(self, run):
        assert run(package({"1.0": [wheel()]})).environment_lag_days == 0

    def test_never_negative(self, run):
        releases = {
            "1.0.1": [wheel(date="2025-06-01")],
            "2.0": [wheel(date="2025-01-01", requires_python=TOO_OLD)],
        }
        assert run(package(releases)).environment_lag_days == 0

    def test_not_available_without_a_candidate(self, run):
        signals = run(package({"1.0": [wheel(requires_python=TOO_OLD)]}))
        assert signals.environment_lag_days is None

    def test_ignores_the_requirement(self, run):
        releases = {"1.0": [wheel(date="2025-01-01")], "2.0": [wheel(date="2025-01-31")]}
        signals = run(package(releases), "<2")
        assert signals.environment_lag_days == 0
        assert signals.requirement_lag_days == 30


class TestDistributionStatus:
    @pytest.mark.parametrize(
        "files, expected",
        [
            ([wheel(), sdist()], "COMPATIBLE_WHEEL"),
            ([wheel("cp312-cp312-win_amd64"), sdist()], "SDIST_ONLY"),
            ([wheel(yanked=True), sdist()], "SDIST_ONLY"),
            ([wheel(requires_python=TOO_OLD), sdist()], "SDIST_ONLY"),
            ([wheel("cp312-cp312-win_amd64")], "NO_CANDIDATE"),
        ],
    )
    def test_status(self, run, files, expected):
        assert run(package({"1.0": files})).distribution_status.value == expected

    def test_depends_on_the_environment_candidate_only(self, run):
        releases = {"1.0": [sdist()], "2.0": [wheel()]}
        assert run(package(releases), "<2").distribution_status.value == "COMPATIBLE_WHEEL"

    def test_package_without_any_files_has_no_candidate(self, run):
        signals = run(package({}))
        assert signals.status.value == "OK"
        assert signals.distribution_status.value == "NO_CANDIDATE"


class TestProjectReleaseAge:
    def age(self, run, releases):
        return run(package(releases)).project_release_age_days

    def test_latest_date_not_highest_version(self, run):
        releases = {"2.0": [wheel(date="2024-01-01")], "1.9.1": [wheel(date="2026-11-14")]}
        assert self.age(run, releases) == 10

    @pytest.mark.parametrize("version", ["2.0a1", "2004d"])
    def test_pre_releases_and_invalid_versions_count(self, run, version):
        releases = {"1.0": [wheel(date="2020-01-01")], version: [wheel(date="2026-11-14")]}
        assert self.age(run, releases) == 10

    def test_yanked_releases_count(self, run):
        releases = {
            "1.0": [wheel(date="2020-01-01")],
            "2.0": [wheel(date="2026-11-14", yanked=True)],
        }
        assert self.age(run, releases) == 10

    def test_a_late_file_does_not_make_a_release_recent(self, run):
        releases = {"1.0": [sdist(date="2014-09-03"), wheel(date="2026-11-14")]}
        assert self.age(run, releases) > 4000

    def test_not_available_without_files(self, run):
        assert self.age(run, {"1.0": []}) is None

    def test_a_release_after_the_reference_time_is_a_failure(self, run):
        signals = run(package({"1.0": [wheel(date="2026-12-01")]}))
        assert signals.status.value == "EXTRACTION_FAILED"


class TestYankedRatio:
    def counts(self, run, releases):
        s = run(package(releases))
        return (s.yanked_releases, s.releases_with_distributions, s.yanked_ratio)

    def test_ratio_and_raw_counts(self, run):
        releases = {"1.0": [wheel()], "2.0": [wheel(yanked=True)]}
        assert self.counts(run, releases) == (1, 2, 0.5)

    @pytest.mark.parametrize("yanked", [False, True])
    def test_releases_without_distributions_are_in_neither_count(self, run, yanked):
        egg = {**sdist(yanked=yanked), "packagetype": "bdist_egg"}
        releases = {"1.0": [wheel()], "2.0": [], "3.0": [egg]}
        assert self.counts(run, releases) == (0, 1, 0.0)

    def test_other_file_types_do_not_affect_whether_a_release_is_yanked(self, run):
        egg = {**sdist(), "packagetype": "bdist_egg"}
        assert self.counts(run, {"1.0": [wheel(yanked=True), egg]}) == (1, 1, 1.0)

    def test_pre_releases_invalid_and_incompatible_releases_are_in_both_counts(self, run):
        releases = {
            "1.0": [wheel()],
            "2.0a1": [wheel(yanked=True)],
            "2004d": [wheel(yanked=True)],
            "0.1": [wheel("cp312-cp312-win_amd64", requires_python=TOO_OLD, yanked=True)],
        }
        assert self.counts(run, releases) == (3, 4, 0.75)

    def test_equivalent_versions_count_once(self, run):
        releases = {
            "1.0": [wheel()],
            "2.0rc1": [wheel(yanked=True)],
            "2.0.rc1": [wheel(yanked=True)],
        }
        assert self.counts(run, releases) == (1, 2, 0.5)

    def test_a_partially_yanked_release_is_not_yanked(self, run):
        assert self.counts(run, {"1.0": [wheel(yanked=True), sdist()]}) == (0, 1, 0.0)

    def test_not_available_without_distributions(self, run):
        assert self.counts(run, {}) == (0, 0, None)


SCORED = (
    "environment_lag_days",
    "distribution_status",
    "project_release_age_days",
    "yanked_releases",
    "releases_with_distributions",
    "yanked_ratio",
)


@pytest.mark.parametrize("specifier", ["", ">=1", "<2", ">=99", "==1.0"])
@pytest.mark.parametrize(
    "releases",
    [
        {"1.0": [sdist()], "2.0": [wheel(yanked=True)], "3.0": [wheel(requires_python=TOO_OLD)]},
        {"1.0": [wheel()], "2.0": [wheel(filename="pkg.whl")]},
        {"1.0": [sdist()], "99.0": [wheel(filename="pkg.whl")]},
        {"1.0": [wheel(requires_python=TOO_OLD)]},
        {"1.0": [wheel()], "2.0a1": [wheel()]},
        {"1.0": [wheel(filename="pkg.whl")]},
        {"1.0": [wheel(filename="pkg.whl"), sdist(requires_python=TOO_OLD)], "2.0": [wheel(yanked=True)]},
        {},
    ],
)
def test_the_requirement_never_affects_scored_signals(run, releases, specifier):
    baseline, required = run(package(releases)), run(package(releases), specifier)
    assert baseline.status == required.status
    assert [getattr(baseline, s) for s in SCORED] == [getattr(required, s) for s in SCORED]


class TestUncertainCandidates:
    BAD = [wheel(filename="pkg.whl")]

    def test_lag_is_not_claimed(self, run):
        signals = run(package({"1.0": [wheel()], "2.0": self.BAD}), "")
        assert signals.environment_candidate == "1.0"
        assert signals.environment_candidate_uncertain
        assert signals.environment_lag_days is None
        assert signals.python_metadata is None
        assert signals.vulnerability_status.value == "UNKNOWN"

    def test_a_compatible_wheel_exists_either_way(self, run):
        signals = run(package({"1.0": [wheel()], "2.0": self.BAD}))
        assert signals.distribution_status.value == "COMPATIBLE_WHEEL"

    def test_sdist_only_is_not_claimed(self, run):
        assert run(package({"1.0": [sdist()], "2.0": self.BAD})).distribution_status is None
        same_release = run(package({"1.0": [sdist(), *self.BAD]}))
        assert same_release.distribution_status is None
        assert same_release.environment_lag_days == 0

    @pytest.mark.parametrize("specifier", [None, "", "<2"])
    def test_a_missing_environment_candidate_is_not_claimed(self, run, specifier):
        releases = {"1.0": self.BAD, "0.9": [wheel(yanked=True, date="2024-01-01")]}
        signals = run(package(releases), specifier)
        assert signals.status.value == "OK"
        assert signals.environment_candidate is None
        assert signals.environment_candidate_uncertain
        assert signals.environment_lag_days is None
        assert signals.distribution_status is None
        assert signals.findings == []
        assert signals.vulnerability_status.value == "UNKNOWN"
        # Not affected by the uncertainty
        assert signals.latest_eligible_release == "1.0"
        assert signals.project_release_age_days == 692
        assert (signals.yanked_releases, signals.releases_with_distributions) == (1, 2)
        assert signals.yanked_ratio == 0.5

    def test_a_requirement_that_excludes_the_unreadable_wheel_has_no_candidate(self, run):
        signals = run(package({"1.0": self.BAD}), ">=2")
        assert [f.value for f in signals.findings] == ["NO_REQUIREMENT_CANDIDATE"]

    def test_a_missing_requirement_candidate_is_not_claimed(self, run):
        signals = run(package({"1.0": [wheel()], "2.0": self.BAD}), ">=2")
        assert signals.status.value == "OK"
        assert signals.requirement_candidate_uncertain
        assert signals.findings == []


class TestFailuresAreNotIncompatibility:
    @pytest.mark.parametrize(
        "metadata",
        [
            None,
            [],
            {},
            {"info": {"version": "1.0"}},
            package({"1.0": [{}]}),
        ],
    )
    def test_extraction_failure_has_no_signals(self, run, metadata):
        self.assert_no_signals(run(metadata, ""), "EXTRACTION_FAILED")

    def test_collection_failure_has_no_signals(self):
        self.assert_no_signals(collection_failed("pkg", "HTTP 404"), "COLLECTION_FAILED")

    def assert_no_signals(self, signals, status):
        assert signals.status.value == status
        assert signals.failure
        assert signals.distribution_status is None
        assert signals.environment_lag_days is None
        assert signals.project_release_age_days is None
        assert signals.yanked_ratio is None
        assert signals.findings == []


class TestFindings:
    def found(self, run, metadata, specifier=None):
        return [f.value for f in run(metadata, specifier).findings]

    def test_none(self, run):
        assert self.found(run, package({"1.0": [wheel()]}), "") == []

    def test_no_environment_candidate(self, run):
        metadata = package({"1.0": [wheel(requires_python=TOO_OLD)]})
        assert self.found(run, metadata, "") == ["NO_ENVIRONMENT_CANDIDATE"]

    def test_no_requirement_candidate(self, run):
        metadata = package({"1.0": [wheel()]})
        assert self.found(run, metadata, ">=2") == ["NO_REQUIREMENT_CANDIDATE"]

    def test_baseline_packages_never_lack_a_requirement_candidate(self, run):
        assert self.found(run, package({"1.0": [wheel()]})) == []


class TestVulnerabilities:
    RECORD = {"id": "PYSEC-1", "aliases": ["CVE-1"], "withdrawn": None}

    def test_reported(self, run):
        signals = run(package({"1.0": [wheel()]}, vulnerabilities=[self.RECORD]), "")
        assert [f.value for f in signals.findings] == ["KNOWN_VULNERABILITY"]
        assert signals.vulnerabilities == [["CVE-1", "PYSEC-1"]]

    def test_records_sharing_an_alias_count_once(self, run):
        records = [
            self.RECORD,
            {"id": "GHSA-2", "aliases": ["CVE-2"]},
            {"id": "GHSA-3", "aliases": ["CVE-1", "CVE-2"]},
            {"id": "GHSA-4", "aliases": None},
        ]
        signals = run(package({"1.0": [wheel()]}, vulnerabilities=records), "")
        assert len(signals.vulnerabilities) == 2

    def test_withdrawn_records_are_ignored(self, run):
        record = {**self.RECORD, "withdrawn": "2025-01-01T00:00:00Z"}
        signals = run(package({"1.0": [wheel()]}, vulnerabilities=[record]), "")
        assert signals.vulnerability_status.value == "NONE_REPORTED"

    def test_unknown_when_the_candidate_is_not_the_described_version(self, run):
        releases = {"1.0": [wheel()], "2.0": [wheel()]}
        metadata = package(releases, version="2.0", vulnerabilities=[self.RECORD])
        signals = run(metadata, "<2")
        assert signals.vulnerability_status.value == "UNKNOWN"
        assert signals.findings == []

    def test_unknown_without_a_candidate(self, run):
        metadata = package({"1.0": [wheel()]}, vulnerabilities=[self.RECORD])
        assert run(metadata, ">=2").vulnerability_status.value == "UNKNOWN"

    def test_versions_are_compared_by_meaning(self, run):
        metadata = package({"1.0": [wheel()]}, version="1.0.0", vulnerabilities=[self.RECORD])
        assert run(metadata, "").vulnerability_status.value == "REPORTED"

    def test_baseline_packages_use_the_environment_candidate(self, run):
        metadata = package({"1.0": [wheel()]}, vulnerabilities=[self.RECORD])
        assert run(metadata).vulnerability_status.value == "REPORTED"

    @pytest.mark.parametrize("order", [1, -1])
    def test_malformed_records_do_not_hide_valid_ones(self, run, order):
        records = [self.RECORD, {}, {"id": "A", "aliases": "CVE-1"}][::order]
        signals = run(package({"1.0": [wheel()]}, vulnerabilities=records), "")
        assert signals.vulnerability_status.value == "REPORTED"
        assert signals.vulnerabilities == [["CVE-1", "PYSEC-1"]]
        assert [f.value for f in signals.findings] == ["KNOWN_VULNERABILITY"]
        assert signals.issues == ["vulnerabilities: 2 malformed records"]

    def test_partly_malformed_records_of_another_version_are_unknown(self, run):
        releases = {"1.0": [wheel()], "2.0": [wheel()]}
        records = [self.RECORD, {}]
        signals = run(package(releases, version="2.0", vulnerabilities=records), "<2")
        assert signals.vulnerability_status.value == "UNKNOWN"
        assert signals.vulnerabilities == signals.findings == []
        assert signals.issues == ["vulnerabilities: 1 malformed records"]

    @pytest.mark.parametrize(
        "broken",
        [
            {"vulnerabilities": None},
            {"vulnerabilities": "x"},
            {"vulnerabilities": ["x"]},
            {"vulnerabilities": [{}]},
            {"vulnerabilities": [{"id": None}]},
            {"vulnerabilities": [{"id": " "}]},
            {"vulnerabilities": [{"id": ["x"]}]},
            {"vulnerabilities": [{"id": "A", "aliases": "CVE-1"}]},
            {"vulnerabilities": [{"id": "A", "aliases": [["CVE-1"]]}]},
            {"vulnerabilities": [{"id": "A", "aliases": [None]}]},
            {"vulnerabilities": [{"id": "A", "withdrawn": True}]},
            {"vulnerabilities": [{**RECORD, "withdrawn": "2025-01-01T00:00:00Z"}, {}]},
            {"info": None},
            {"info": {}},
            {"info": {"version": "not a version"}},
            {"info": {"version": 1}},
        ],
    )
    def test_malformed_security_data_affects_nothing_else(self, run, broken):
        releases = {"1.0": [wheel()]}
        signals, healthy = run(package(releases, **broken), ""), run(package(releases), "")
        assert signals.status.value == "OK"
        assert signals.vulnerability_status.value == "UNKNOWN"
        assert signals.vulnerabilities == signals.findings == []
        assert len(signals.issues) == 1
        assert [getattr(signals, s) for s in SCORED] == [getattr(healthy, s) for s in SCORED]


class TestContext:
    @pytest.mark.parametrize(
        "files, expected",
        [
            ([wheel(requires_python=">=3.8")], "DECLARED_COMPATIBLE"),
            ([wheel(requires_python=None)], "UNSPECIFIED"),
            ([wheel(requires_python="")], "UNSPECIFIED"),
            ([wheel(requires_python="!=3.0*")], "INVALID"),
            ([wheel(requires_python=">=3.8"), sdist()], "UNSPECIFIED"),
            ([wheel(requires_python=">=3.8"), sdist(requires_python="!=3.0*")], "INVALID"),
        ],
    )
    def test_python_metadata(self, run, files, expected):
        assert run(package({"1.0": files})).python_metadata.value == expected

    def test_python_metadata_describes_rc_or_ec(self, run):
        metadata = package({"1.0": [wheel()], "2.0": [wheel(requires_python=">=3.8")]})
        assert run(metadata).python_metadata.value == "DECLARED_COMPATIBLE"
        assert run(metadata, "<2").python_metadata.value == "UNSPECIFIED"

    def test_no_python_metadata_without_a_candidate(self, run):
        assert run(package({"1.0": [wheel(requires_python=TOO_OLD)]})).python_metadata is None
        assert run(package({"1.0": [wheel(requires_python=">=3.8")]}), ">=2").python_metadata is None

    def test_issues_are_reported(self, run):
        releases = {
            "1.0": [wheel(), wheel(filename="pkg.whl"), sdist(requires_python="!=3.0*")],
            "1.0.0": [wheel()],
            "2004d": [wheel()],
        }
        assert run(package(releases)).issues == [
            "1 invalid version strings",
            "1 invalid requires_python values",
            "1 unreadable wheel filenames",
            "equivalent versions merged: 1.0, 1.0.0",
        ]


def test_same_input_gives_the_same_json(run):
    metadata = package({"1.0": [wheel()], "2.0": [wheel(requires_python=TOO_OLD)]})
    first, second = (json.dumps(run(metadata, "").to_dict()) for _ in range(2))
    assert first == second


def test_reference_time_needs_a_time_zone(target):
    with pytest.raises(ValueError):
        extract("pkg", package({}), target, datetime(2026, 11, 24))

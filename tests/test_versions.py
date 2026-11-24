import pytest
from packaging.specifiers import SpecifierSet

from conftest import sdist, wheel
from dependency_risk.versions import ExtractionError, parse_releases, rejections, select

TOO_OLD = "<3"


def chosen(releases, target, specifier=None):
    spec = None if specifier is None else SpecifierSet(specifier)
    result = select(parse_releases(releases), target, spec)
    return tuple(r.name if r else None for r in (result.ler, result.ec, result.rc))


def reasons(releases, target, specifier=None):
    parsed = parse_releases(releases)
    spec = None if specifier is None else SpecifierSet(specifier)
    result = select(parsed, target, spec)
    passed_over = rejections(parsed, result.ec if spec is None else result.rc, target, spec)
    return {r.name: [x.value for x in why] for r, why in passed_over}


def test_versions_are_compared_as_versions(target):
    assert chosen({"1.9": [wheel()], "1.10": [wheel()]}, target, "") == ("1.10",) * 3


def test_the_three_versions_can_all_differ(target):
    releases = {"1.0": [wheel()], "2.0": [wheel()], "3.0": [wheel(requires_python=TOO_OLD)]}
    assert chosen(releases, target, "<2") == ("3.0", "2.0", "1.0")


def test_baseline_packages_have_no_requirement_candidate(target):
    assert chosen({"1.0": [wheel()]}, target) == ("1.0", "1.0", None)


def test_highest_version_wins_over_most_recent_upload(target):
    releases = {"2.0": [wheel(date="2024-01-01")], "1.9.1": [wheel(date="2025-01-01")]}
    assert chosen(releases, target, "") == ("2.0",) * 3


class TestPreReleases:
    def test_stable_is_preferred(self, target):
        assert chosen({"1.0": [wheel()], "2.0a1": [wheel()]}, target, "") == ("1.0",) * 3

    def test_used_when_there_is_no_stable_release(self, target):
        assert chosen({"1.0a1": [wheel()], "1.0b2": [wheel()]}, target, "") == ("1.0b2",) * 3

    def test_applies_separately_to_ec(self, target):
        releases = {"1.0": [wheel(requires_python=TOO_OLD)], "2.0b1": [wheel()]}
        assert chosen(releases, target, "") == ("1.0", "2.0b1", "2.0b1")

    def test_applies_separately_to_rc(self, target):
        releases = {"1.0": [wheel()], "2.0b1": [wheel()]}
        assert chosen(releases, target, ">=1.5") == ("1.0", "1.0", "2.0b1")

    def test_development_releases_are_pre_releases(self, target):
        assert chosen({"1.0": [wheel()], "2.0.dev1": [wheel()]}, target) == ("1.0", "1.0", None)

    def test_post_releases_are_stable(self, target):
        assert chosen({"1.0": [wheel()], "1.0.post1": [wheel()]}, target)[1] == "1.0.post1"

    def test_a_yanked_stable_release_does_not_block_a_pre_release(self, target):
        releases = {"1.0": [wheel(yanked=True)], "2.0a1": [wheel()]}
        assert chosen(releases, target) == ("2.0a1", "2.0a1", None)


class TestEligibility:
    def test_yanked_release_is_skipped(self, target):
        releases = {"1.0": [wheel()], "2.0": [wheel(yanked=True), sdist(yanked=True)]}
        assert chosen(releases, target)[:2] == ("1.0", "1.0")

    def test_one_file_that_is_not_yanked_is_enough(self, target):
        assert chosen({"1.0": [wheel(yanked=True), sdist()]}, target)[1] == "1.0"

    def test_release_without_files_is_skipped(self, target):
        assert chosen({"1.0": [wheel()], "2.0": []}, target)[0] == "1.0"

    def test_other_file_types_are_not_distributions(self, target):
        egg = {**sdist(), "packagetype": "bdist_egg"}
        assert chosen({"1.0": [wheel()], "2.0": [egg]}, target)[0] == "1.0"

    def test_invalid_version_is_skipped(self, target):
        assert chosen({"1.0": [wheel()], "2004d": [wheel()]}, target)[0] == "1.0"

    def test_no_releases(self, target):
        assert chosen({}, target, "") == (None, None, None)


class TestUsability:
    @pytest.mark.parametrize("value", [None, "", ">=3.8", "!=3.0*", "not a specifier"])
    def test_missing_or_invalid_requires_python_does_not_exclude(self, target, value):
        assert chosen({"1.0": [wheel(requires_python=value)]}, target)[1] == "1.0"

    @pytest.mark.parametrize("value", ["<3", ">=3.13", ">=3.12.1", "<3.12"])
    def test_requires_python_excludes(self, target, value):
        assert chosen({"1.0": [wheel(requires_python=value)]}, target)[1] is None

    def test_sdist_is_usable_when_no_wheel_matches(self, target):
        assert chosen({"1.0": [wheel("cp312-cp312-win_amd64"), sdist()]}, target)[1] == "1.0"

    def test_wheel_for_another_platform_is_not_usable(self, target):
        assert chosen({"1.0": [wheel("cp312-cp312-win_amd64")]}, target)[:2] == ("1.0", None)


class TestUnreadableWheels:
    """The filename hides whether the wheel would have been selected."""

    BAD = [wheel(filename="pkg.whl")]

    def uncertain(self, releases, target, specifier=""):
        result = select(parse_releases(releases), target, SpecifierSet(specifier))
        return result.ec_uncertain, result.rc_uncertain

    def test_a_missing_candidate_is_uncertain(self, target):
        assert chosen({"1.0": self.BAD}, target, "") == ("1.0", None, None)
        assert self.uncertain({"1.0": self.BAD}, target) == (True, True)
        assert self.uncertain({"1.0": self.BAD}, target, ">=2") == (True, False)

    def test_a_preferred_release_makes_the_candidate_uncertain(self, target):
        releases = {"1.0": [wheel()], "2.0": self.BAD}
        assert chosen(releases, target, "")[1:] == ("1.0", "1.0")
        assert self.uncertain(releases, target) == (True, True)

    def test_only_releases_that_satisfy_the_requirement_affect_rc(self, target):
        releases = {"1.0": [wheel()], "2.0": self.BAD}
        assert self.uncertain(releases, target, "<2") == (True, False)
        assert self.uncertain(releases, target, ">=2") == (True, True)

    @pytest.mark.parametrize(
        "other",
        [
            {"0.9": BAD},
            {"2.0a1": BAD},
            {"2.0": [wheel(filename="pkg.whl", yanked=True), sdist(requires_python=TOO_OLD)]},
            {"2.0": [wheel(filename="pkg.whl", requires_python=TOO_OLD)]},
            {"2004d": BAD},
        ],
    )
    def test_other_releases_do_not(self, target, other):
        assert self.uncertain({"1.0": [wheel()], **other}, target) == (False, False)

    def test_a_stable_release_is_preferred_over_a_higher_pre_release(self, target):
        assert self.uncertain({"1.0": self.BAD, "2.0a1": [wheel()]}, target) == (True, True)


class TestEquivalentVersions:
    """Modelled on pillow, which lists 3.1.0rc1 and 3.1.0.rc1."""

    RELEASES = {
        "1.0": [wheel(date="2025-01-02", filename="a-1.0-py3-none-any.whl")],
        "1.0.0": [sdist(date="2025-01-01")],
    }

    def test_become_one_release_without_losing_data(self):
        (release,) = parse_releases(self.RELEASES)
        assert release.raw_versions == ("1.0", "1.0.0")
        assert [f.filename for f in release.files] == ["pkg-1.0.tar.gz", "a-1.0-py3-none-any.whl"]
        assert release.date.date().isoformat() == "2025-01-01"

    def test_input_order_does_not_matter(self):
        backwards = dict(reversed(self.RELEASES.items()))
        assert parse_releases(backwards) == parse_releases(self.RELEASES)

    def test_all_files_count_for_selection(self, target):
        releases = {"1.0": [wheel(requires_python=TOO_OLD)], "1.0.0": [wheel()]}
        assert chosen(releases, target)[1] == "1.0"

    def test_yanked_only_if_every_distribution_is(self):
        partly = parse_releases({"1.0": [wheel(yanked=True)], "1.0.0": [wheel()]})
        fully = parse_releases({"1.0": [wheel(yanked=True)], "1.0.0": [wheel(yanked=True)]})
        assert [r.yanked for r in partly + fully] == [False, True]

    def test_invalid_versions_are_never_merged(self):
        assert len(parse_releases({"2004d": [wheel()], "2004e": [wheel()]})) == 2

    @pytest.mark.parametrize("other", ["1.0.post1", "1.0rc1", "1!1.0", "1.0+local"])
    def test_different_versions_are_not_merged(self, other):
        assert len(parse_releases({"1.0": [wheel()], other: [wheel()]})) == 2


class TestRejections:
    def test_every_reason(self, target):
        releases = {
            "1.0": [wheel()],
            "2.0": [wheel(yanked=True)],
            "3.0": [wheel(requires_python=TOO_OLD)],
            "4.0": [wheel("cp312-cp312-win_amd64")],
            "5.0": [],
            "6.0a1": [wheel()],
            "7.0": [wheel()],
            "8.0": [wheel(filename="pkg.whl")],
        }
        assert reasons(releases, target, "<1.5") == {
            "8.0": ["INVALID_WHEEL_NAME", "REQUIREMENT"],
            "7.0": ["REQUIREMENT"],
            "6.0a1": ["PRE_RELEASE", "REQUIREMENT"],
            "5.0": ["NO_DISTRIBUTION", "REQUIREMENT"],
            "4.0": ["NO_MATCHING_WHEEL", "REQUIREMENT"],
            "3.0": ["PYTHON_EXCLUDED", "REQUIREMENT"],
            "2.0": ["REQUIREMENT", "YANKED"],
        }

    def test_one_release_can_have_several_file_reasons(self, target):
        mixed = [wheel(yanked=True), sdist(requires_python=TOO_OLD)]
        assert reasons({"1.0": [wheel()], "2.0": mixed}, target) == {
            "2.0": ["PYTHON_EXCLUDED", "YANKED"]
        }

    def test_stable_releases_are_explained_when_a_pre_release_is_chosen(self, target):
        releases = {"1.0": [wheel(requires_python=TOO_OLD)], "0.9b1": [wheel()]}
        assert reasons(releases, target) == {"1.0": ["PYTHON_EXCLUDED"]}

    def test_older_releases_are_not_listed(self, target):
        assert reasons({"1.0": [wheel()], "0.9": [wheel(yanked=True)]}, target) == {}


class TestMalformedMetadata:
    @pytest.mark.parametrize("releases", [None, [], "x"])
    def test_releases_must_be_an_object(self, releases):
        with pytest.raises(ExtractionError):
            parse_releases(releases)

    @pytest.mark.parametrize("files", [None, {}, ["x"]])
    def test_files_must_be_a_list_of_objects(self, files):
        with pytest.raises(ExtractionError):
            parse_releases({"1.0": files})

    @pytest.mark.parametrize("key", ["filename", "packagetype", "yanked", "upload_time_iso_8601"])
    def test_required_file_fields(self, key):
        file = wheel()
        del file[key]
        with pytest.raises(ExtractionError):
            parse_releases({"1.0": [file]})

    @pytest.mark.parametrize("value", ["yesterday", "2025-01-01T00:00:00", 5])
    def test_upload_time_must_be_a_time_with_a_zone(self, value):
        with pytest.raises(ExtractionError):
            parse_releases({"1.0": [wheel(upload_time_iso_8601=value)]})


def test_release_date_is_the_earliest_upload():
    files = [wheel(date="2022-05-04"), sdist(date="2014-09-03")]
    assert parse_releases({"1.0": files})[0].date.date().isoformat() == "2014-09-03"


def test_selection_does_not_depend_on_input_order(target):
    releases = {"1.0": [wheel()], "3.0": [wheel(yanked=True)], "2.0": [wheel()]}
    backwards = dict(reversed(releases.items()))
    assert chosen(releases, target, "") == chosen(backwards, target, "")

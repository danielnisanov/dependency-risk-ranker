import gzip
import json
import shutil

import pytest

from conftest import package as metadata
from conftest import sdist, wheel
from dependency_risk import processing, recommendations, scoring, snapshot
from dependency_risk.config import parse_requirements
from packaging.version import Version

from dependency_risk.recommendations import (
    ALTERNATIVE_PUBLISHER,
    FORK,
    NOT_PREFERABLE,
    ORIGINAL_PUBLISHER,
    RECOMMENDED,
    THIRD_PARTY,
    TO_REVIEW,
    decide,
    evaluate_alternatives,
    own_statements,
    statements_about,
)
from test_fetch import NAMES, http_error, response
from test_processing import answer, made  # noqa: F401 (fixtures)
from test_snapshot import build, collect  # noqa: F401 (fixtures)

STDLIB = "In Python 3.4, widget is now part of the standard library."
KNOWN = {"widget": {}, "gadget": {}, "asyncio": {}, "requests": {}}


def assessment(findings=(), lag=0.0, age=0.5, distribution=0.0, score=50.0, coverage="FULL", reason=None):
    return {
        "rank": 1,
        "name": "widget",
        "priority": "CRITICAL" if findings else "STANDARD",
        "risk_score": score,
        "score_coverage": coverage,
        "unavailable_reason": reason,
        "findings": list(findings),
        "raw": {"environment_lag_days": 0, "project_release_age_days": 400, "distribution_status": "COMPATIBLE_WHEEL"},
        "normalized": {
            "environment_lag_days": lag,
            "project_release_age_days": age,
            "distribution_status": distribution,
        },
    }


def signals(ec="1.0", rc="1.0", ler="1.0", lag=0, age=400, distribution="COMPATIBLE_WHEEL"):
    return {
        "environment_candidate": ec,
        "requirement_candidate": rc,
        "latest_eligible_release": ler,
        "environment_lag_days": lag,
        "project_release_age_days": age,
        "distribution_status": distribution,
    }


def facts(stdlib=None, removable=None, unmaintained=None, backport=None, fixed=None, vulnerable=None, wheel=None, bound=None):
    return {
        "python": "3.12",
        "standard_library": stdlib,
        "removable": bool(stdlib) if removable is None else removable,
        "unmaintained": unmaintained,
        "backport": backport,
        "texts_available": True,
        "fixed_version": fixed,
        "vulnerable_version": Version(vulnerable) if vulnerable else None,
        "wheel_upgrade": wheel,
        "python_upper_bound": bound,
        "requirement": ">=1",
    }


STDLIB_FACT = {"text": STDLIB, "python": "3.4", "module": None}


def option(name, status, kind, score=10.0, findings=(), distribution="COMPATIBLE_WHEEL"):
    """An evaluated alternative, as evaluate_alternatives returns it."""
    return {
        "name": name,
        "status": status,
        "strongest_evidence": kind,
        "evidence": [{"alternative": name, "type": kind, "source": "helper" if kind == THIRD_PARTY else name, "text": "t"}],
        "risk_score": score,
        "findings": list(findings),
        "raw": {"distribution_status": distribution},
    }


GOOD = option("better", RECOMMENDED, ALTERNATIVE_PUBLISHER)
MAYBE = option("maybe", TO_REVIEW, THIRD_PARTY, score=3.7)
WORSE = option("worse", NOT_PREFERABLE, ALTERNATIVE_PUBLISHER, score=90.0)


def result(**kwargs):
    return decide(
        kwargs.pop("assessment", assessment()),
        kwargs.pop("signals", signals()),
        kwargs.pop("facts", facts()),
        kwargs.pop("alternatives", []),
    )


def action(**kwargs):
    found = result(**kwargs)
    return found["action"], found["target"], found["addresses"]


class TestDecisionOrder:
    VULNERABLE = assessment(["KNOWN_VULNERABILITY"])

    def test_vulnerability_with_an_explicit_fix_is_upgraded(self):
        found = result(assessment=self.VULNERABLE, facts=facts(fixed="1.1", stdlib=STDLIB_FACT))
        assert (found["action"], found["target"], found["addresses"]) == ("UPGRADE", "1.1", "KNOWN_VULNERABILITY")
        assert found["remaining_findings"] == []
        assert "not known" in found["explanation"]  # never presented as safe

    def test_vulnerability_without_a_fix_but_in_the_standard_library_is_removed(self):
        assert action(assessment=self.VULNERABLE, facts=facts(stdlib=STDLIB_FACT), alternatives=[GOOD])[0] == "REMOVE"

    def test_vulnerability_without_a_fix_is_replaced_by_a_recommended_alternative(self):
        assert action(assessment=self.VULNERABLE, alternatives=[GOOD])[:2] == ("REPLACE", "better")

    def test_vulnerability_with_an_alternative_to_review_is_reviewed(self):
        found = result(assessment=self.VULNERABLE, alternatives=[MAYBE, WORSE])
        assert (found["action"], found["target"]) == ("REVIEW", None)
        assert "maybe" in found["explanation"] and "worse" not in found["explanation"]
        assert found["remaining_findings"] == ["KNOWN_VULNERABILITY"]

    def test_vulnerability_without_anything_is_reviewed_without_inventing_a_name(self):
        found = result(assessment=self.VULNERABLE)
        assert (found["action"], found["target"]) == ("REVIEW", None)
        assert "names no reliable alternative" in found["explanation"]

    def test_one_action_is_not_presented_as_fixing_several_findings(self):
        both = assessment(["NO_REQUIREMENT_CANDIDATE", "KNOWN_VULNERABILITY"])
        found = result(assessment=both, facts=facts(fixed="1.1"))
        assert found["addresses"] == "KNOWN_VULNERABILITY"
        assert found["remaining_findings"] == ["NO_REQUIREMENT_CANDIDATE"]
        assert "does not address NO_REQUIREMENT_CANDIDATE" in found["explanation"]

    @pytest.mark.parametrize(
        "kwargs, expected",
        [
            ({"facts": facts(stdlib=STDLIB_FACT)}, "REMOVE"),
            ({"alternatives": [GOOD]}, "REPLACE"),
            ({"alternatives": [MAYBE]}, "REVIEW"),
            ({}, "REVIEW"),
        ],
    )
    def test_no_environment_candidate(self, kwargs, expected):
        found = action(assessment=assessment(["NO_ENVIRONMENT_CANDIDATE"], lag=None), signals=signals(ec=None, rc=None), **kwargs)
        assert found[0] == expected

    def test_no_requirement_candidate_pins_the_usable_version_with_a_check(self):
        found = result(assessment=assessment(["NO_REQUIREMENT_CANDIDATE"]), signals=signals(ec="2.0", rc=None))
        assert (found["action"], found["target"], found["addresses"]) == ("PIN", "2.0", "NO_REQUIREMENT_CANDIDATE")
        assert "functional check" in found["explanation"]

    def test_never_pins_a_vulnerable_version(self):
        found = action(assessment=assessment(["NO_REQUIREMENT_CANDIDATE"]), signals=signals(ec="2.0", rc=None), facts=facts(vulnerable="2.0"))
        assert found[0] == "REVIEW"

    def test_never_upgrades_only_because_a_newer_version_exists(self):
        assert action(signals=signals(rc="1.0", ec="2.0"))[0] == "DO_NOTHING"

    def test_upgrade_to_a_version_with_a_compatible_wheel(self):
        assert action(signals=signals(rc="1.0", ec="2.0"), facts=facts(wheel="2.0")) == ("UPGRADE", "2.0", "distribution_status")

    def test_never_upgrades_to_a_vulnerable_version(self):
        assert action(signals=signals(rc="1.0", ec="2.0"), facts=facts(wheel="2.0", vulnerable="2.0"))[0] != "UPGRADE"

    def test_no_score_is_reviewed(self):
        assert action(assessment=assessment(score=None, coverage="UNAVAILABLE", reason="COLLECTION_FAILED: x"))[0] == "REVIEW"

    def test_standard_library_comes_before_versions_and_alternatives(self):
        found = action(facts=facts(stdlib=STDLIB_FACT, wheel="2.0"), signals=signals(rc="1.0", ec="2.0"), alternatives=[GOOD])
        assert found[:2] == ("REMOVE", "standard library")

    def test_standard_library_module_is_the_target(self):
        stdlib = {**STDLIB_FACT, "module": "unittest.mock"}
        assert action(facts=facts(stdlib=stdlib))[:2] == ("REMOVE", "unittest.mock")

    def test_standard_library_without_a_fitting_version_is_reviewed(self):
        found = result(facts=facts(stdlib={**STDLIB_FACT, "python": None}, removable=False))
        assert (found["action"], found["recommendation"]) == ("REVIEW", "Review dependency necessity")

    def test_backport_is_reviewed_not_removed(self):
        found = result(facts=facts(backport={"text": "Backport of x", "python": "3.4"}))
        assert (found["action"], found["recommendation"]) == ("REVIEW", "Review dependency necessity")
        assert "backport of Python 3.4 functionality" in found["explanation"]
        assert "redundant on Python 3.12" in found["explanation"] and "package-specific behaviour" in found["explanation"]

    def test_lag_alone_is_never_pinned(self):
        found = result(assessment=assessment(lag=0.99, age=0.1), signals=signals(ec="1.0", ler="2.0", lag=300), facts=facts(bound="<3.12"))
        assert (found["action"], found["addresses"]) == ("REVIEW", "environment_lag_days")
        assert "requires Python <3.12" in found["explanation"] and "cannot fix" in found["explanation"]

    def test_lag_with_a_recommended_alternative_is_replaced(self):
        found = action(assessment=assessment(lag=0.99, age=0.1), signals=signals(lag=300), alternatives=[GOOD])
        assert found[:2] == ("REPLACE", "better")

    def test_sdist_only(self):
        found = action(assessment=assessment(age=0.2, distribution=0.95), signals=signals(distribution="SDIST_ONLY"))
        assert found == ("REVIEW", None, "distribution_status")

    def test_declared_unmaintained(self):
        assert action(facts=facts(unmaintained={"text": "unmaintained"}))[0] == "REVIEW"
        assert action(facts=facts(unmaintained={"text": "unmaintained"}), alternatives=[GOOD])[0] == "REPLACE"

    def test_age_alone_states_the_findings_not_a_task(self):
        found = result(assessment=assessment(age=0.9996))
        assert (found["action"], found["recommendation"]) == ("DO_NOTHING", "Retain for now")
        assert "no release in 400 days, older than 99.9% of the baseline" in found["explanation"]
        assert "Compatible distribution metadata" in found["explanation"]
        assert "Runtime compatibility has not been verified" in found["explanation"]
        assert "Check that" not in found["explanation"]

    def test_no_risk_at_all(self):
        assert action(assessment=assessment(age=0.0, score=0.0))[0] == "DO_NOTHING"

    def test_alternatives_that_are_not_preferable_change_nothing(self):
        assert action(alternatives=[WORSE])[0] == "DO_NOTHING"
        assert action(facts=facts(unmaintained={"text": "x"}), alternatives=[WORSE])[0] == "REVIEW"

    def test_alternative_to_review_makes_review(self):
        found = result(alternatives=[MAYBE])
        assert found["action"] == "REVIEW" and "maybe" in found["explanation"]

    def test_same_score_different_reasons_different_actions(self):
        by_lag = result(assessment=assessment(lag=0.9, age=0.0), signals=signals(lag=50))
        by_age = result(assessment=assessment(lag=0.0, age=0.9))
        assert by_lag["risk_score"] == by_age["risk_score"]
        assert (by_lag["action"], by_age["action"]) == ("REVIEW", "DO_NOTHING")

    def test_drivers_are_shares_of_the_squared_score(self):
        found = result(assessment=assessment(lag=0.6, age=0.8, distribution=0.0))
        shares = {k: v["share"] for k, v in found["drivers"].items()}
        assert shares == pytest.approx({"environment_lag_days": 0.36, "project_release_age_days": 0.64, "distribution_status": 0.0})

    def test_partial_score_drivers_leave_out_the_missing_lag(self):
        assert result(assessment=assessment(lag=None, age=0.5, distribution=0.5))["drivers"]["environment_lag_days"]["share"] is None

    def test_every_result_carries_the_caveat(self):
        assert "unknown" in result()["caveat"]


class TestExplanations:
    """The five approved text fixes: vulnerabilities, alternatives, Do nothing, standard library, pre-releases."""

    REPORTED = {**signals(), "vulnerabilities": [["CVE-1", "GHSA-1"], ["CVE-2"]]}

    def vulnerable(self, **kwargs):
        return result(assessment={**assessment(["KNOWN_VULNERABILITY"]), "vulnerability_status": "REPORTED"}, signals=self.REPORTED, **kwargs)

    def test_vulnerabilities_are_in_the_output_and_the_explanation(self):
        found = self.vulnerable()
        assert found["vulnerability_status"] == "REPORTED"
        assert found["vulnerabilities"] == [["CVE-1", "GHSA-1"], ["CVE-2"]]
        assert found["explanation"].startswith("2 reported vulnerabilities in 1.0 (CVE-1, CVE-2), with no listed fix.")

    def test_listed_fix_is_named_but_not_called_safe(self):
        found = self.vulnerable(facts=facts(fixed="1.1"))
        assert found["recommendation"] == "Upgrade to 1.1"
        assert "lists 1.1 as fixed" in found["explanation"] and "not known" in found["explanation"]

    @pytest.mark.parametrize("status", ["NONE_REPORTED", "UNKNOWN"])
    def test_other_vulnerability_statuses_are_kept_apart(self, status):
        found = result(assessment={**assessment(), "vulnerability_status": status})
        assert found["vulnerability_status"] == status and found["vulnerabilities"] == []
        assert "vulnerab" not in found["explanation"]

    def test_alternative_to_review_is_a_concrete_option(self):
        found = self.vulnerable(alternatives=[MAYBE])
        assert (found["action"], found["recommendation"]) == ("REVIEW", "Evaluate replacing with maybe")
        assert "maybe has a Risk Score of 3.7 vs. 50.0, no critical findings and a compatible wheel." in found["explanation"]
        assert "A third party (helper) says it can replace the package." in found["explanation"]
        assert found["explanation"].endswith("Before switching: verify API compatibility.")

    @pytest.mark.parametrize(
        "kind, text",
        [
            (ORIGINAL_PUBLISHER, "The package's own description points to x."),
            (ALTERNATIVE_PUBLISHER, "x describes itself as a replacement."),
            (FORK, "says it is a fork; a fork does not promise compatibility."),
        ],
    )
    def test_evidence_strength_is_stated(self, kind, text):
        status = TO_REVIEW if kind == FORK else RECOMMENDED
        found = result(alternatives=[option("x", status, kind, distribution="SDIST_ONLY")])
        assert text in found["explanation"] and "compatible wheel" not in found["explanation"]

    def test_replace_names_the_alternative(self):
        found = result(alternatives=[GOOD])
        assert found["recommendation"] == "Replace with better" and "better has a Risk Score of 10.0 vs. 50.0" in found["explanation"]

    def test_standard_library_module_and_migration_step(self):
        found = result(facts=facts(stdlib={**STDLIB_FACT, "python": "3.3", "module": "unittest.mock"}))
        assert found["recommendation"] == "Migrate to unittest.mock"
        assert found["explanation"] == (
            "Part of the standard library since Python 3.3, by its own description; the target is Python 3.12. "
            "Update imports to unittest.mock and verify the functionality the code uses before removing the dependency."
        )

    def test_standard_library_without_a_module(self):
        found = result(facts=facts(stdlib=STDLIB_FACT))
        assert found["recommendation"] == "Remove and use the standard library"
        assert "since Python 3.4" in found["explanation"] and "the target is Python 3.12" in found["explanation"]

    @pytest.mark.parametrize("version, flagged", [("2.0rc1", True), ("2.0", False)])
    def test_pre_release_pin_is_flagged(self, version, flagged):
        found = result(assessment=assessment(["NO_REQUIREMENT_CANDIDATE"]), signals=signals(ec=version, rc=None))
        assert found["action"] == "PIN"
        assert ("is a pre-release, not a stable version" in found["explanation"]) is flagged

    def test_pre_release_fix_is_flagged(self):
        found = self.vulnerable(facts=facts(fixed="1.1b2"))
        assert "1.1b2 is a pre-release, not a stable version; moving to it needs extra consideration." in found["explanation"]


def text(description, summary=None):
    return {"summary": summary, "description": description}


def vulnerable(releases, fixed_in, version="1.0"):
    records = [{"id": str(i), "fixed_in": f} for i, f in enumerate(fixed_in)]
    return metadata(releases, version=version, vulnerabilities=records)


class TestFacts:
    NONE = own_statements("widget", None, KNOWN)

    def gather(self, target, meta=None, own=None, **kwargs):
        return recommendations.gather_facts(signals(**kwargs), meta, own or self.NONE, target, None)

    def test_standard_library_only_from_a_later_python_is_not_removable(self, target):
        later = own_statements("widget", text("In Python 3.13, widget is now part of the standard library."), KNOWN)
        assert later["standard_library"]["python"] == "3.13"
        assert self.gather(target, own=later)["removable"] is False
        assert self.gather(target, own=own_statements("widget", text(STDLIB), KNOWN))["removable"] is True

    def test_standard_library_without_a_version_is_not_removable(self, target):
        own = own_statements("widget", text("This module is already included in the standard library."), KNOWN)
        found = self.gather(target, own=own)
        assert found["standard_library"] and found["removable"] is False

    def test_fixed_version_is_compared_as_a_version(self, target):
        meta = vulnerable({"1.9": [wheel()], "1.10": [wheel()]}, [["1.10"]], version="1.9")
        assert self.gather(target, meta, rc="1.9")["fixed_version"] == "1.10"

    def test_only_listed_versions_are_fixes(self, target):
        meta = vulnerable({"1.0": [wheel()], "1.1": [wheel()], "2.0": [wheel()]}, [["1.1"]])
        assert self.gather(target, meta, rc="1.0")["fixed_version"] == "1.1"
        older = vulnerable({"0.9": [wheel()], "1.0": [wheel()], "2.0": [wheel()]}, [["0.9"]])
        assert self.gather(target, older, rc="1.0")["fixed_version"] is None
        missing = vulnerable({"1.0": [wheel()], "2.0": [wheel()]}, [["1.5"]])
        assert self.gather(target, missing, rc="1.0")["fixed_version"] is None

    def test_equivalent_versions_match(self, target):
        meta = vulnerable({"1.0": [wheel()], "1.1": [wheel()]}, [["1.1.0"]])
        assert self.gather(target, meta, rc="1.0")["fixed_version"] == "1.1"

    def test_every_vulnerability_must_list_the_fix(self, target):
        releases = {"1.0": [wheel()], "1.1": [wheel()], "1.2": [wheel()]}
        assert self.gather(target, vulnerable(releases, [["1.1", "1.2"], ["1.2"]]), rc="1.0")["fixed_version"] == "1.2"
        assert self.gather(target, vulnerable(releases, [["1.1"], ["1.2"]]), rc="1.0")["fixed_version"] is None
        assert self.gather(target, vulnerable(releases, [["1.1"], []]), rc="1.0")["fixed_version"] is None

    def test_fix_must_be_usable_on_the_target(self, target):
        meta = vulnerable({"1.0": [wheel()], "1.1": [wheel(requires_python="<3")]}, [["1.1"]])
        assert self.gather(target, meta, rc="1.0")["fixed_version"] is None

    def test_vulnerable_version_ignores_withdrawn_reports(self, target):
        meta = metadata({"1.0": [wheel()]}, vulnerabilities=[{"id": "A", "fixed_in": [], "withdrawn": "2025-01-01"}])
        assert self.gather(target, meta)["vulnerable_version"] is None
        meta = metadata({"1.0": [wheel()]}, vulnerabilities=[{"id": "A", "fixed_in": []}])
        assert self.gather(target, meta)["vulnerable_version"] == Version("1.0")

    @pytest.mark.parametrize(
        "broken", [None, "x", [None], [{"id": "A", "fixed_in": "1.1"}], [{"id": "A", "fixed_in": ["bad version"]}]]
    )
    def test_malformed_vulnerability_data(self, target, broken):
        meta = metadata({"1.0": [wheel()], "1.1": [wheel()], "2.0": [wheel()]}, vulnerabilities=broken)
        assert self.gather(target, meta, rc="1.0")["fixed_version"] is None

    def test_wheel_upgrade(self, target):
        meta = metadata({"1.0": [sdist()], "2.0": [wheel()]})
        assert self.gather(target, meta, rc="1.0", ec="2.0")["wheel_upgrade"] == "2.0"
        both = metadata({"1.0": [wheel()], "2.0": [wheel()]})
        assert self.gather(target, both, rc="1.0", ec="2.0")["wheel_upgrade"] is None
        assert self.gather(target, meta, rc="2.0", ec="2.0")["wheel_upgrade"] is None

    def test_upper_bound(self, target):
        bounded = metadata({"2.0": [wheel(requires_python="<3.12,>=3.8"), sdist(requires_python=">=3.9,<3.11")]})
        assert self.gather(target, bounded, ler="2.0")["python_upper_bound"] == "<3.11,>=3.9 | <3.12,>=3.8"

    @pytest.mark.parametrize("other", [None, ">=3.8", ">=3.13"])
    def test_no_upper_bound_when_another_file_may_fit_or_says_nothing(self, target, other):
        meta = metadata({"2.0": [wheel(requires_python="<3.12"), sdist(requires_python=other)]})
        assert self.gather(target, meta, ler="2.0")["python_upper_bound"] is None

    def test_upper_bound_ignores_yanked_files(self, target):
        meta = metadata({"2.0": [wheel(requires_python="<3.12"), sdist(requires_python=">=3.8", yanked=True)]})
        assert self.gather(target, meta, ler="2.0")["python_upper_bound"] == "<3.12"


class TestOwnStatements:
    def own(self, description, summary=None, name="widget"):
        return own_statements(name, text(description, summary), KNOWN)

    def test_standard_library_with_version(self):
        assert self.own(STDLIB)["standard_library"]["python"] == "3.4"

    def test_standard_library_module(self):
        found = self.own(
            "widget is now part of the Python standard library, available as `unittest.mock <https://x>`_ in Python 3.3 onwards."
        )
        assert found["standard_library"]["module"] == "unittest.mock"
        assert found["standard_library"]["python"] == "3.3"

    def test_line_breaks_do_not_matter(self):
        assert self.own("It is already included in the\nstandard\n  library.")["standard_library"]["python"] is None

    def test_mentioning_the_standard_library_is_not_enough(self):
        assert self.own("Uses the standard library only.")["standard_library"] is None

    @pytest.mark.parametrize(
        "sentence",
        [
            "In Python 3.4, asyncio is now part of the standard library.",
            "Is now part of the standard library.",
            "Since widget 2, asyncio is now part of the standard library.",
        ],
    )
    def test_standard_library_statement_must_be_about_the_package(self, sentence):
        assert self.own(sentence)["standard_library"] is None

    @pytest.mark.parametrize(
        "sentence",
        [
            "In Python 3.5 and later, the widget module lives in the stdlib.",
            "Python 3 users should not install it, since the package is already included in the standard library.",
        ],
    )
    def test_standard_library_statement_about_itself(self, sentence):
        assert self.own(sentence)["standard_library"]

    @pytest.mark.parametrize(
        "sentence, expected",
        [
            ("**Attention:** this module isn't maintained anymore.", True),
            ("This project is no longer maintained.", True),
            ("widget is deprecated.", True),
            ("The foo() method is deprecated.", False),
            ("Python 2 support is deprecated.", False),
            ("gadget is no longer maintained.", False),
        ],
    )
    def test_unmaintained_project_not_a_deprecated_method(self, sentence, expected):
        assert bool(self.own(sentence)["unmaintained"]) is expected

    def test_backport_only_from_the_summary(self):
        found = self.own("x", summary="Backport of Python 3.4 enum")["backport"]
        assert found == {"text": "Backport of Python 3.4 enum", "python": "3.4"}
        assert self.own("Uses a backport of something.")["backport"] is None

    def test_pointer_needs_a_pypi_link_and_a_pointer_word(self):
        pointed = self.own("Please consider the `gadget <https://pypi.org/project/gadget/>`_ project instead.")
        assert [(p["alternative"], p["type"], p["source"]) for p in pointed["pointers"]] == [("gadget", ORIGINAL_PUBLISHER, "widget")]
        assert self.own("Docs: https://pypi.org/project/gadget/ .")["pointers"] == []
        assert self.own("Use gadget instead.")["pointers"] == []
        assert self.own("Do not use https://pypi.org/project/gadget/ instead.")["pointers"] == []

    def test_missing_texts(self):
        found = own_statements("widget", None, KNOWN)
        assert found["texts_available"] is False and found["pointers"] == []


class TestStatementsAbout:
    TEXTS = {
        "widget": text("A widget."),
        "requests": text("HTTP."),
        "gadget": text("Gadget is a drop-in replacement for widget."),
        "helper": text("Helpful. Gadget can act as a drop-in replacement for Widget through its API."),
        "linked": text("- [Gadget](https://gadget.example/) can act as a drop-in replacement for widget."),
        "users": text("For requests users gadget is a drop-in replacement for widget."),
        "forker": text("Forker is a fork of widget."),
        "selfish": text("This project is a successor to widget."),
        "unlike": text("Unlike requests, our package is a replacement for widget."),
        "negated": text("Gadget is not a replacement for widget."),
        "attribute": text("A thing that is a drop-in replacement for widget.Path objects."),
        "prefix": text("Gadget is a drop-in replacement for widgetry."),
        "similar": text("Widgets, widget-like things and the widget project are mentioned here."),
        "unknown": text("Unlisted is a drop-in replacement for widget."),
    }

    def found(self):
        return {(e["alternative"], e["type"], e["source"]) for e in statements_about(["widget"], self.TEXTS)["widget"]}

    def test_relations_and_who_states_them(self):
        assert self.found() == {
            ("gadget", ALTERNATIVE_PUBLISHER, "gadget"),
            ("gadget", THIRD_PARTY, "helper"),
            ("gadget", THIRD_PARTY, "linked"),
            ("gadget", THIRD_PARTY, "users"),
            ("forker", FORK, "forker"),
            ("selfish", ALTERNATIVE_PUBLISHER, "selfish"),
            ("unlike", ALTERNATIVE_PUBLISHER, "unlike"),
        }

    def test_text_is_kept_as_evidence(self):
        texts = [e["text"] for e in statements_about(["widget"], self.TEXTS)["widget"]]
        assert "Gadget is a drop-in replacement for widget." in texts

    def test_no_names_no_statements(self):
        assert statements_about([], self.TEXTS) == {}


ORIGINAL = {"priority": "STANDARD", "risk_score": 50.0}
CRITICAL_ORIGINAL = {"priority": "CRITICAL", "risk_score": 5.0}


def alternative(priority="STANDARD", score=10.0, status="OK", ec="1.0"):
    return {"priority": priority, "risk_score": score, "status": status, "environment_candidate": ec}


class TestCompare:
    @pytest.mark.parametrize(
        "original, other, strongest, expected",
        [
            (ORIGINAL, alternative(score=10.0), ALTERNATIVE_PUBLISHER, RECOMMENDED),
            (ORIGINAL, alternative(score=10.0), ORIGINAL_PUBLISHER, RECOMMENDED),
            (ORIGINAL, alternative(score=10.0), THIRD_PARTY, TO_REVIEW),
            (ORIGINAL, alternative(score=10.0), FORK, TO_REVIEW),
            (ORIGINAL, alternative(score=60.0), ALTERNATIVE_PUBLISHER, NOT_PREFERABLE),
            (ORIGINAL, alternative(score=50.0), ALTERNATIVE_PUBLISHER, NOT_PREFERABLE),
            (ORIGINAL, alternative(score=None), ALTERNATIVE_PUBLISHER, TO_REVIEW),
            # Critical findings come before the score.
            (CRITICAL_ORIGINAL, alternative(score=90.0), ALTERNATIVE_PUBLISHER, RECOMMENDED),
            (ORIGINAL, alternative(priority="CRITICAL", score=1.0), ALTERNATIVE_PUBLISHER, NOT_PREFERABLE),
            (CRITICAL_ORIGINAL, alternative(priority="CRITICAL", score=1.0), ALTERNATIVE_PUBLISHER, NOT_PREFERABLE),
            (ORIGINAL, alternative(ec=None), ALTERNATIVE_PUBLISHER, NOT_PREFERABLE),
            (ORIGINAL, alternative(status="COLLECTION_FAILED"), ALTERNATIVE_PUBLISHER, NOT_PREFERABLE),
        ],
    )
    def test_priority_then_score_then_evidence(self, original, other, strongest, expected):
        status, reason = recommendations._compare(original, other, strongest)
        assert status == expected and reason

    def test_both_critical_keeps_the_critical_risk(self):
        found = recommendations._compare(CRITICAL_ORIGINAL, alternative(priority="CRITICAL"), ALTERNATIVE_PUBLISHER)
        assert "critical risk remains" in found[1]


class TestEvaluateAlternatives:
    EVIDENCE = [
        {"alternative": "gadget", "type": THIRD_PARTY, "source": "helper", "text": "t"},
        {"alternative": "gadget", "type": ALTERNATIVE_PUBLISHER, "source": "gadget", "text": "t"},
        {"alternative": "absent", "type": ORIGINAL_PUBLISHER, "source": "widget", "text": "t"},
        {"alternative": "other", "type": ALTERNATIVE_PUBLISHER, "source": "other", "text": "t"},
    ]

    def evaluate(self, target, releases, original=ORIGINAL):
        from conftest import REFERENCE

        stats = processing.normalization.build(
            [
                {"status": "OK", "environment_lag_days": 0, "project_release_age_days": a, "distribution_status": "COMPATIBLE_WHEEL"}
                for a in (0, 100, 10_000)
            ]
        )
        meta = {"gadget": metadata(releases), "other": metadata({"1.0": [sdist(date="2000-01-01")]})}
        texts = {"gadget": text("x", "Gadget summary")}
        return evaluate_alternatives(self.EVIDENCE, meta, texts, stats, target, REFERENCE, original)

    def test_scored_with_the_same_model_and_shown_with_reasons(self, target):
        found = {a["name"]: a for a in self.evaluate(target, {"1.0": [wheel(date="2026-11-01")]})}
        gadget = found["gadget"]
        assert gadget["status"] == RECOMMENDED and "lower Risk Score" in gadget["reason"]
        assert gadget["strongest_evidence"] == ALTERNATIVE_PUBLISHER and len(gadget["evidence"]) == 2
        assert gadget["summary"] == "Gadget summary" and gadget["risk_score"] < 50
        assert gadget["vulnerability_status"] == "NONE_REPORTED" and gadget["findings"] == []
        assert set(gadget["normalized"]) == set(gadget["raw"])
        assert found["absent"]["status"] == TO_REVIEW and "not in the snapshot" in found["absent"]["reason"]
        assert found["other"]["status"] == NOT_PREFERABLE and "higher" in found["other"]["reason"]

    def test_order_recommended_then_to_review_then_not_preferable(self, target):
        found = self.evaluate(target, {"1.0": [wheel(date="2026-11-01")]})
        assert [a["name"] for a in found] == ["gadget", "absent", "other"]

    def test_incompatible_alternatives_are_not_preferable(self, target):
        found = {a["name"]: a for a in self.evaluate(target, {"1.0": [wheel(requires_python="<3")]})}
        assert found["gadget"]["status"] == NOT_PREFERABLE


@pytest.fixture
def prepared(collect, target):  # noqa: F811
    """A built snapshot with processed signals, statistics and recommendation texts."""
    descriptions = {
        "alpha": "In Python 3.8, alpha is now part of the standard library.",
        "beta": "Beta is a drop-in replacement for gamma.",
        "gamma": "Gamma tools.",
        "delta": "Delta.",
    }
    answers = {}
    for name, description in descriptions.items():
        data = json.loads(answer(name) if name in ("alpha", "beta", "gamma") else response(name))
        data["info"]["description"] = description
        data["info"]["summary"] = f"{name} summary"
        answers[name] = json.dumps(data).encode()
    root = collect(**answers)
    path = snapshot.finalize(root / "work", root / "snapshots", root / "raw")
    active = snapshot.load(path)
    directory = root / "processed"
    processing.process(active, target, directory, report=lambda line: None)
    processing.process_recommendation_metadata(active, root / "raw" / path.name, directory, report=lambda line: None)
    return active, directory, root / "raw" / path.name


class TestRecommendationTexts:
    def test_built_from_raw_and_valid(self, prepared):
        active, directory, _ = prepared
        texts = processing.load_recommendation_metadata(active, directory)
        assert texts["beta"] == {"summary": "beta summary", "description": "Beta is a drop-in replacement for gamma."}
        assert sorted(texts) == ["alpha", "beta", "delta", "gamma"]

    def test_up_to_date_is_not_rebuilt_and_no_raw_is_needed(self, prepared, tmp_path):
        active, directory, _ = prepared
        before = (directory / processing.RECOMMENDATION_FILE).read_bytes()
        messages = []
        processing.process_recommendation_metadata(active, tmp_path / "missing", directory, report=messages.append)
        assert "up to date" in messages[0]
        assert (directory / processing.RECOMMENDATION_FILE).read_bytes() == before

    def test_without_raw_nothing_is_built(self, prepared, tmp_path):
        active, directory, _ = prepared
        (directory / processing.RECOMMENDATION_FILE).unlink()
        messages = []
        assert processing.process_recommendation_metadata(active, tmp_path / "missing", directory, report=messages.append) is None
        assert "cannot be built" in messages[0]

    def test_raw_from_another_collection_is_refused(self, prepared):
        active, directory, raw = prepared
        (directory / processing.RECOMMENDATION_FILE).unlink()
        record = json.loads(gzip.decompress((raw / "raw" / "_alpha.json.gz").read_bytes()))
        record["fetched_at"] = "2000-01-01T00:00:00+00:00"
        (raw / "raw" / "_alpha.json.gz").write_bytes(gzip.compress(json.dumps(record).encode()))
        with pytest.raises(processing.ProcessedError, match="another collection"):
            processing.process_recommendation_metadata(active, raw, directory, report=lambda line: None)

    @pytest.mark.parametrize(
        "damage",
        [
            lambda d: {**d, "texts_sha256": "0"},
            lambda d: {**d, "provenance": {**d["provenance"], "snapshot_id": "x"}},
            lambda d: {**d, "packages": {k: v for k, v in d["packages"].items() if k != "alpha"}},
            lambda d: {**d, "packages": {**d["packages"], "aaaaaaaaa": {"summary": None, "description": None}}},
            lambda d: {**d, "packages": {("zeta" if k == "alpha" else k): v for k, v in d["packages"].items()}},
            lambda d: {**d, "packages": {k: (v if k != "alpha" else ["x"]) for k, v in d["packages"].items()}},
            lambda d: {**d, "packages": {**d["packages"], "alpha": {"summary": "x"}}},
            lambda d: {**d, "packages": {**d["packages"], "alpha": {"summary": "x", "description": "y", "more": 1}}},
            lambda d: {**d, "packages": {**d["packages"], "alpha": {"summary": 1, "description": "y"}}},
            lambda d: {**d, "packages": list(d["packages"])},
            lambda d: {**d, "schema_version": 9},
        ],
    )
    def test_texts_that_do_not_fit_are_rejected(self, prepared, damage):
        active, directory, _ = prepared
        self.rewrite(directory, damage)
        with pytest.raises(processing.ProcessedError):
            processing.load_recommendation_metadata(active, directory)

    def test_missing_and_empty_texts_are_allowed(self, prepared):
        active, directory, _ = prepared
        self.rewrite(directory, lambda d: {**d, "packages": {**d["packages"], "alpha": {"summary": None, "description": ""}}})
        assert processing.load_recommendation_metadata(active, directory)["alpha"] == {"summary": None, "description": ""}

    @staticmethod
    def rewrite(directory, change):
        """Changes the file and, unless the change is to the checksum, keeps the checksum right."""
        path = directory / processing.RECOMMENDATION_FILE
        data = change(json.loads(gzip.decompress(path.read_bytes())))
        if data["texts_sha256"] != "0":
            data["texts_sha256"] = processing._checksum(data["packages"])
        path.write_bytes(gzip.compress(json.dumps(data).encode()))

    def test_deterministic_file(self, prepared, tmp_path):
        active, directory, raw = prepared
        processing.process_recommendation_metadata(active, raw, tmp_path, report=lambda line: None)
        assert (tmp_path / processing.RECOMMENDATION_FILE).read_bytes() == (directory / processing.RECOMMENDATION_FILE).read_bytes()


class TestEndToEnd:
    def run(self, prepared, target, text_):
        active, directory, _ = prepared
        return recommendations.recommend_requirements(active, target, directory, parse_requirements(text_))

    def test_recommendations_follow_the_ranking_without_changing_it(self, prepared, target):
        active, directory, _ = prepared
        requirements = parse_requirements("alpha\nbeta\ngamma\ndelta")
        ranked = scoring.assess_requirements(active, target, directory, requirements)
        found = recommendations.recommend_requirements(active, target, directory, requirements)
        assert [(r["name"], r["risk_score"], r["priority"]) for r in found] == [
            (r["name"], r["risk_score"], r["priority"]) for r in ranked
        ]

    def test_actions_from_metadata(self, prepared, target):
        found = {r["name"]: r for r in self.run(prepared, target, "alpha\nbeta\ngamma\ndelta")}
        assert found["alpha"]["action"] == "REMOVE"
        assert found["alpha"]["evidence"][0]["text"].startswith("In Python 3.8")
        assert found["gamma"]["findings"] == ["NO_ENVIRONMENT_CANDIDATE"]
        assert found["gamma"]["alternatives"][0]["name"] == "beta"
        assert found["gamma"]["alternatives"][0]["strongest_evidence"] == ALTERNATIVE_PUBLISHER

    def test_count_limits_the_recommendations(self, prepared, target):
        active, directory, _ = prepared
        found = recommendations.recommend_requirements(active, target, directory, parse_requirements("alpha\nbeta\ngamma"), count=2)
        assert len(found) == 2

    def test_any_requirements_and_unknown_packages(self, prepared, target):
        found = self.run(prepared, target, "unknown\ndelta")
        assert {r["name"]: r["action"] for r in found} == {"delta": "DO_NOTHING", "unknown": "REVIEW"}

    def test_deterministic(self, prepared, target):
        first = json.dumps(self.run(prepared, target, "alpha\nbeta\ngamma\ndelta"), default=str)
        assert json.dumps(self.run(prepared, target, "alpha\nbeta\ngamma\ndelta"), default=str) == first

    def test_needs_the_recommendation_texts(self, prepared, target):
        active, directory, _ = prepared
        (directory / processing.RECOMMENDATION_FILE).unlink()
        with pytest.raises(processing.ProcessedError):
            self.run(prepared, target, "alpha")

    def test_works_from_a_copy_without_raw_data(self, prepared, target, tmp_path):
        active, directory, raw = prepared
        shutil.rmtree(raw)
        assert len(self.run(prepared, target, "alpha\nbeta")) == 2

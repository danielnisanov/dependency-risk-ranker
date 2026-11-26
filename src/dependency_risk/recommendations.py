"""Recommendations for the riskiest packages. Definitions: RISK_MODEL.md, section 13.

PyPI JSON metadata only: structured fields, and a few conservative patterns in summaries and descriptions.
No manual table of alternatives, no AI and no semantic search. Recommendations never change scores or ranks:
the rank decides which packages get one, and the reasons behind the score decide which action fits. When the
evidence is not strong enough, the answer is Review, never a guess.
"""

import math
import re
from collections.abc import Mapping
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
from packaging.version import InvalidVersion, Version

from . import processing, scoring, snapshot
from .config import Target
from .signals import extract
from .versions import Release, parse_releases

UPGRADE, PIN, REMOVE, REPLACE, REVIEW, DO_NOTHING = "UPGRADE", "PIN", "REMOVE", "REPLACE", "REVIEW", "DO_NOTHING"

# Who states that one package can take the place of another, strongest first.
ORIGINAL_PUBLISHER = "ORIGINAL_PUBLISHER"  # the original package points to it
ALTERNATIVE_PUBLISHER = "ALTERNATIVE_PUBLISHER"  # the alternative says it replaces the original
THIRD_PARTY = "THIRD_PARTY"  # a third package says so
FORK = "FORK"  # someone says it is a fork; a fork does not promise compatibility
STRENGTH = (ORIGINAL_PUBLISHER, ALTERNATIVE_PUBLISHER, THIRD_PARTY, FORK)
RELIABLE = (ORIGINAL_PUBLISHER, ALTERNATIVE_PUBLISHER)
# What an alternative is, compared with the original.
RECOMMENDED, TO_REVIEW, NOT_PREFERABLE = "RECOMMENDED", "TO_REVIEW", "NOT_PREFERABLE"

CAVEAT = (
    "Installed versions and how the code uses the package are unknown: check imports and behaviour "
    "before changing the dependency. Nothing is changed automatically."
)

# A reference to the package itself, or to another package, decides whom a statement is about.
SELF = r"\b(?:it|we|(?:this|the|our)\s+(?:\w+\s+)?(?:package|project|library|module))\b"
NEGATION = re.compile(r"\b(?:not|never|no|isn'?t|aren'?t|cannot|can'?t|don'?t)\b", re.I)
STDLIB = re.compile(
    r"(?:is\s+now|now)\s+part\s+of\s+the\s+(?:Python\s+)?standard\s+library"
    r"|already\s+included\s+in\s+the\s+standard\s+library|lives\s+in\s+the\s+stdlib",
    re.I,
)
UNMAINTAINED = re.compile(
    r"\b(?:is\s+)?(?:no\s+longer\s+maintained|not\s+maintained\s+anymore|isn'?t\s+maintained\s+anymore"
    r"|unmaintained|deprecated)\b",
    re.I,
)
BACKPORT = re.compile(r"\bbackport(?:ed|s)?\b", re.I)
POINTER = re.compile(r"\binstead\b|\bsuperseded\s+by\b|\breplaced\s+by\b|\bsuccessor\b", re.I)
PYPI_LINK = re.compile(r"pypi\.(?:python\.)?org/(?:pypi|project)/([A-Za-z0-9][A-Za-z0-9._-]*)", re.I)
MODULE = re.compile(r"available\s+as\s+[`'\"]*([A-Za-z_][\w.]*[A-Za-z_])", re.I)
PYTHON_VERSION = re.compile(r"Python\s+(\d+(?:\.\d+)?)|\b(\d+\.\d+)\s+(?:and\s+later|onwards|or\s+later)", re.I)
RELATION = (
    r"(?P<relation>(?:drop-in\s+)?replacement\s+for|fork\s+of|successor\s+(?:to|of))\s+"
    r"(?:the\s+)?[`'\"*]*(?P<name>{names})(?![\w-]|\.\w)"
)
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*[A-Za-z0-9]")
SENTENCE = re.compile(r"(?<=[.!?])\s+|\n\s*\n")
CLAUSE = re.compile(r"[,;:](?=\s)")  # not the colon of a URL


def recommend_requirements(
    active: snapshot.Snapshot,
    target: Target,
    directory: Path,
    requirements: Mapping[str, Requirement],
    count: int = 10,
) -> list[dict]:
    """One recommendation for each of the `count` highest ranked packages of any requirements file."""
    return analyze(active, target, directory, requirements, count)[1]


def analyze(
    active: snapshot.Snapshot,
    target: Target,
    directory: Path,
    requirements: Mapping[str, Requirement],
    count: int = 10,
) -> tuple[list[dict], list[dict]]:
    """The full ranking and the recommendations for its first `count` packages, from one extraction."""
    statistics = processing.load_statistics(active, target, directory)
    texts = processing.load_recommendation_metadata(active, directory)
    extracted = snapshot.extract_required(active, target, requirements)
    ranking = scoring.rank(scoring.assess(p, statistics) for p in extracted.values())
    ranked = ranking[:count]
    names = [a["name"] for a in ranked]
    about = statements_about(names, texts)
    own = {name: own_statements(name, texts.get(name), texts) for name in names}
    wanted = set(names).union(*({e["alternative"] for e in about[n] + own[n]["pointers"]} for n in names))
    metadata = {name: data for name, data in active.packages() if name in wanted}
    result = []
    for assessment in ranked:
        name = assessment["name"]
        signals = extracted[name].to_dict()
        alternatives = evaluate_alternatives(
            about[name] + own[name]["pointers"], metadata, texts, statistics, target, active.reference_time, assessment
        )
        facts = gather_facts(signals, metadata.get(name), own[name], target, requirements.get(name))
        result.append(decide(assessment, signals, facts, alternatives))
    return ranking, result


def own_statements(name: str, text: Mapping | None, known: Mapping) -> dict:
    """What a package says about itself. A statement counts only if the last package named before it,
    in the same clause, is the package itself ("it", "this module", or its name)."""
    result = {
        "texts_available": text is not None,
        "standard_library": None,
        "unmaintained": None,
        "backport": None,
        "pointers": [],
    }
    if text is None:
        return result
    summary = text.get("summary") if isinstance(text.get("summary"), str) else ""
    if BACKPORT.search(summary):
        result["backport"] = {"text": _clean(summary), "python": _python_version(summary)}
    for sentence in _sentences(text):
        match = STDLIB.search(sentence)
        if result["standard_library"] is None and match and _about_self(sentence[: match.start()], name, known):
            module = MODULE.search(sentence)
            result["standard_library"] = {
                "text": _clean(sentence),
                "python": _python_version(sentence),
                "module": module.group(1) if module else None,
            }
        match = UNMAINTAINED.search(sentence)
        if result["unmaintained"] is None and match and _about_self(sentence[: match.start()], name, known):
            result["unmaintained"] = {"text": _clean(sentence)}
        if POINTER.search(sentence) and not NEGATION.search(sentence):
            for link in PYPI_LINK.findall(sentence):
                other = canonicalize_name(link)
                if other != name and all(p["alternative"] != other for p in result["pointers"]):
                    result["pointers"].append(
                        {"alternative": other, "type": ORIGINAL_PUBLISHER, "source": name, "text": _clean(sentence)}
                    )
    return result


def statements_about(names: list[str], texts: Mapping[str, Mapping]) -> dict[str, list[dict]]:
    """Statements in other packages' texts that some package replaces, succeeds or forks one of `names`.
    The original's name must stand alone (`pathlib.Path` and `pathlib2` are not `pathlib`), the clause
    must not be negated, and the package it is about must be identifiable; otherwise it is ignored."""
    found = {name: [] for name in names}
    if not names:
        return found
    alternation = "|".join(re.escape(n).replace(r"\-", "[-_.]") for n in sorted(names, key=len, reverse=True))
    pattern = re.compile(RELATION.format(names=alternation), re.I)
    for source in sorted(texts):
        if not pattern.search(_joined(texts[source])):
            continue
        for sentence in _sentences(texts[source]):
            for match in pattern.finditer(sentence):
                original = canonicalize_name(match.group("name"))
                clause = CLAUSE.split(sentence[: match.start()])[-1]
                if original not in found or original == source or NEGATION.search(clause):
                    continue
                subject = _last_reference(clause, source, texts, exclude=original)
                if subject is None:
                    continue
                if match.group("relation").lower().startswith("fork"):
                    kind = FORK
                else:
                    kind = ALTERNATIVE_PUBLISHER if subject == source else THIRD_PARTY
                entry = {"alternative": subject, "type": kind, "source": source, "text": _clean(sentence)}
                if entry not in found[original]:
                    found[original].append(entry)
    return found


def evaluate_alternatives(
    evidence: list[dict],
    metadata: Mapping[str, dict],
    texts: Mapping[str, Mapping],
    statistics: Mapping,
    target: Target,
    reference_time,
    original: Mapping,
) -> list[dict]:
    """Each alternative with the same model and baseline, which it never joins. Critical findings come
    before the score, as in the ranking."""
    by_name: dict[str, list[dict]] = {}
    for e in evidence:
        by_name.setdefault(e["alternative"], []).append(e)
    result = []
    for name in sorted(by_name):
        items = sorted(by_name[name], key=lambda e: (STRENGTH.index(e["type"]), e["source"], e["text"]))
        entry = {
            "name": name,
            "summary": (texts.get(name) or {}).get("summary"),
            "evidence": items,
            "strongest_evidence": items[0]["type"],
        }
        if name not in metadata:
            entry.update(status=TO_REVIEW, reason="not in the snapshot, so it has no risk score")
            result.append(entry)
            continue
        assessed = scoring.assess(extract(name, metadata[name], target, reference_time), statistics)
        entry.update(
            {k: assessed[k] for k in ("priority", "risk_score", "score_coverage", "raw", "normalized", "findings")},
            vulnerability_status=assessed["vulnerability_status"],
            environment_candidate=assessed["environment_candidate"],
        )
        entry["status"], entry["reason"] = _compare(original, assessed, entry["strongest_evidence"])
        result.append(entry)
    order = (RECOMMENDED, TO_REVIEW, NOT_PREFERABLE)
    return sorted(
        result,
        key=lambda a: (
            order.index(a["status"]),
            STRENGTH.index(a["strongest_evidence"]),
            a["risk_score"] if a.get("risk_score") is not None else 101,
            a["name"],
        ),
    )


def gather_facts(
    signals: Mapping, metadata: Mapping | None, own: Mapping, target: Target, requirement: Requirement | None
) -> dict:
    """Structured facts for the decision. Nothing here assumes which version is installed."""
    python = Version("{}.{}".format(*target.python[:2]))
    releases = _releases(metadata)
    stdlib = own["standard_library"]
    backport = own["backport"]
    rc, ec = _version(signals.get("requirement_candidate")), _version(signals.get("environment_candidate"))
    return {
        "python": str(python),
        "standard_library": stdlib,
        # Remove only when the stated Python version is known and not newer than the target.
        "removable": bool(stdlib and stdlib["python"] and Version(stdlib["python"]) <= python),
        "unmaintained": own["unmaintained"],
        "backport": backport if backport and (not backport["python"] or Version(backport["python"]) <= python) else None,
        "texts_available": own["texts_available"],
        "fixed_version": _fixed_version(releases, metadata, rc, target),
        "vulnerable_version": _vulnerable_version(metadata),
        "wheel_upgrade": _wheel_upgrade(releases, rc, ec, target),
        "python_upper_bound": _upper_bound(releases, _version(signals.get("latest_eligible_release")), target),
        "requirement": str(requirement.specifier) if requirement is not None else None,
    }


def decide(assessment: Mapping, signals: Mapping, facts: Mapping, alternatives: list[dict]) -> dict:
    """Five steps, first match wins (RISK_MODEL.md section 13):
    1. critical findings, 2. a redundant dependency, 3. a version change with a concrete benefit,
    4. a replacement on reliable evidence, 5. Review if a problem remains, otherwise Do nothing."""
    drivers = _drivers(assessment)
    findings = list(assessment["findings"])
    ec = signals.get("environment_candidate")
    vulnerable = facts["vulnerable_version"]
    ec_vulnerable = ec is not None and vulnerable is not None and _version(ec) == vulnerable
    recommended = next((a for a in alternatives if a["status"] == RECOMMENDED), None)
    candidates = [a for a in alternatives if a["status"] == TO_REVIEW]
    stdlib = facts["standard_library"] or {}
    action = {}

    def choose(kind, target, addresses, headline, why):
        action.update(action=kind, target=target, addresses=addresses, recommendation=headline, explanation=why)

    def remove(addresses, before=""):
        module = stdlib.get("module")
        headline = f"Migrate to {module}" if module else "Remove and use the standard library"
        step = (
            f"Update imports to {module} and verify the functionality the code uses before removing the dependency."
            if module
            else "Verify that the code uses only what the standard library provides before removing the dependency."
        )
        why = f"Part of the standard library since Python {stdlib['python']}, by its own description; the target is Python {facts['python']}. {step}"
        choose(REMOVE, module or "standard library", addresses, headline, f"{before}{why}")

    def replace(addresses, before=""):
        why = _alternative_text(recommended, assessment)
        choose(REPLACE, recommended["name"], addresses, f"Replace with {recommended['name']}", f"{before}{why}")

    def fallback(addresses, before):
        """Review: a replacement is needed, but no reliable alternative was found."""
        if candidates:
            names = " or ".join(a["name"] for a in candidates)
            choose(REVIEW, None, addresses, f"Evaluate replacing with {names}", f"{before}{_alternative_text(candidates[0], assessment)}")
        else:
            choose(REVIEW, None, addresses, "Review: no fix or reliable alternative found", f"{before}The metadata names no reliable alternative.")

    # 1. Critical findings.
    if "KNOWN_VULNERABILITY" in findings:
        reported = _vulnerability_text(signals)
        if facts["fixed_version"]:
            fixed = facts["fixed_version"]
            why = f"{reported}; every report lists {fixed} as fixed, and it is usable on the target. Vulnerabilities not in this data are not known."
            choose(UPGRADE, fixed, "KNOWN_VULNERABILITY", f"Upgrade to {fixed}", why)
        elif facts["removable"]:
            remove("KNOWN_VULNERABILITY", f"{reported}, with no listed fix. ")
        elif recommended:
            replace("KNOWN_VULNERABILITY", f"{reported}, with no listed fix. ")
        else:
            fallback("KNOWN_VULNERABILITY", f"{reported}, with no listed fix. ")
    elif "NO_ENVIRONMENT_CANDIDATE" in findings:
        why = "No release is usable on the target. "
        if facts["removable"]:
            remove("NO_ENVIRONMENT_CANDIDATE", why)
        elif recommended:
            replace("NO_ENVIRONMENT_CANDIDATE", why)
        else:
            fallback("NO_ENVIRONMENT_CANDIDATE", why)
    elif "NO_REQUIREMENT_CANDIDATE" in findings:
        why = f"The requirement {facts['requirement']} allows no release usable on the target. "
        if facts["removable"]:
            remove("NO_REQUIREMENT_CANDIDATE", why)
        elif ec_vulnerable:
            choose(REVIEW, None, "NO_REQUIREMENT_CANDIDATE", "Review: the only usable version is vulnerable", f"{why}The usable version {ec} has a reported vulnerability.")
        else:
            choose(PIN, ec, "NO_REQUIREMENT_CANDIDATE", f"Pin to {ec}", f"{why}{ec} is the newest usable version. Run a functional check after changing the requirement.")
    # 2. A redundant dependency.
    elif facts["removable"]:
        remove(drivers["main"])
    # 3. A version change with a concrete benefit.
    elif facts["wheel_upgrade"] and not ec_vulnerable:
        upgrade = facts["wheel_upgrade"]
        choose(UPGRADE, upgrade, "distribution_status", f"Upgrade to {upgrade}", f"The required version has no wheel for the target; {upgrade} has one, so installing needs no build.")
    # 4. A replacement on reliable evidence.
    elif recommended:
        replace(drivers["main"])
    # 5. Review or Do nothing.
    else:
        problems = _problems(assessment, signals, facts)
        if candidates:
            names = " or ".join(a["name"] for a in candidates)
            texts = [_alternative_text(candidates[0], assessment)] + [text for _, text in problems]
            choose(REVIEW, None, drivers["main"], f"Evaluate replacing with {names}", " ".join(texts))
        elif problems:
            choose(REVIEW, None, drivers["main"], problems[0][0], " ".join(text for _, text in problems))
        elif assessment["risk_score"] == 0 or drivers["main"] is None:
            choose(DO_NOTHING, None, None, "Retain", "No signal shows risk. Runtime compatibility has not been verified.")
        else:
            choose(DO_NOTHING, None, drivers["main"], "Retain for now", _retain(signals, drivers))

    if action["action"] in (UPGRADE, PIN) and _version(action["target"]).is_prerelease:
        action["explanation"] += f" {action['target']} is a pre-release, not a stable version; moving to it needs extra consideration."
    # Review and Do nothing change nothing, so they address no finding.
    addressed = action["addresses"] if action["action"] in (UPGRADE, PIN, REMOVE, REPLACE) else None
    remaining = [f for f in findings if f != addressed]
    if addressed in findings and remaining:
        action["explanation"] += f" This does not address {', '.join(remaining)}."
    return {
        "rank": assessment["rank"],
        "name": assessment["name"],
        "priority": assessment["priority"],
        "risk_score": assessment["risk_score"],
        "score_coverage": assessment["score_coverage"],
        "findings": findings,
        **action,
        "remaining_findings": remaining,
        "vulnerability_status": assessment.get("vulnerability_status"),
        "vulnerabilities": signals.get("vulnerabilities") or [],
        "drivers": drivers["signals"],
        "versions": {
            "latest_eligible": signals.get("latest_eligible_release"),
            "environment_candidate": ec,
            "requirement_candidate": signals.get("requirement_candidate"),
            "requirement": facts["requirement"],
        },
        "evidence": [
            {"kind": kind, **facts[kind]}
            for kind in ("standard_library", "unmaintained", "backport")
            if facts[kind]
        ],
        "alternatives": alternatives,
        "texts_available": facts["texts_available"],
        "caveat": CAVEAT,
    }


def _problems(assessment: Mapping, signals: Mapping, facts: Mapping) -> list[tuple[str, str]]:
    """Problems that remain without a reliable fix, each with a short recommendation. Any one makes the
    answer Review; the first gives the recommendation."""
    problems = []
    if assessment["risk_score"] is None:
        problems.append(("Review: no Risk Score", f"No Risk Score: {assessment['unavailable_reason']}."))
    if facts["unmaintained"]:
        problems.append(("Look for a maintained replacement", "The package says it is not maintained, and the metadata names no reliable replacement."))
    if facts["standard_library"] and not facts["removable"]:
        problems.append(("Review dependency necessity", f"The package says it is part of the standard library, without a Python version that can be compared with the target Python {facts['python']}. Check whether the code needs anything beyond the standard library."))
    if facts["backport"]:
        since = f" of Python {facts['backport']['python']} functionality" if facts["backport"]["python"] else ""
        problems.append(("Review dependency necessity", f"A backport{since}, by its summary, so it may be redundant on Python {facts['python']}. Check whether the code relies on package-specific behaviour."))
    if signals.get("environment_lag_days"):
        bound = f" (the latest release requires Python {facts['python_upper_bound']})" if facts["python_upper_bound"] else ""
        problems.append(("Review: newer releases do not fit the target", f"Newer releases are not usable on the target{bound}; the usable one is {signals['environment_lag_days']} days older. A version change cannot fix this."))
    if signals.get("distribution_status") == "SDIST_ONLY":
        problems.append(("Review: installing needs a build", "Only a source distribution is usable on the target, so installing needs a build."))
    return problems


def _retain(signals: Mapping, drivers: Mapping) -> str:
    """Do nothing: what the metadata shows, and why no change is justified."""
    days = signals.get("project_release_age_days")
    share = drivers["signals"]["project_release_age_days"]["normalized"]
    # Rounded down, so a package is never said to be older than the whole baseline unless it is.
    position = f", older than {math.floor(share * 1000) / 10}% of the baseline" if share is not None else ""
    return (
        f"Compatible distribution metadata, but no release in {days} days{position}. No metadata evidence "
        "supports a specific replacement or version change. Runtime compatibility has not been verified."
    )


def _vulnerability_text(signals: Mapping) -> str:
    """The reported vulnerabilities of the required version, one identifier per vulnerability."""
    groups = signals.get("vulnerabilities") or []
    ids = ", ".join(group[0] for group in groups if group)
    count = f"{len(groups)} reported vulnerabilit{'y' if len(groups) == 1 else 'ies'}" if groups else "Reported vulnerabilities"
    version = signals.get("requirement_candidate")
    return f"{count} in {version}" + (f" ({ids})" if ids else "")


def _alternative_text(alternative: Mapping, original: Mapping) -> str:
    """Why an alternative may be better, how strong the evidence is, and what to check before switching."""
    name = alternative["name"]
    if alternative.get("risk_score") is None:
        facts = f"{name} is not in the baseline snapshot, so it has no Risk Score."
    else:
        wheel = " and a compatible wheel" if alternative["raw"]["distribution_status"] == "COMPATIBLE_WHEEL" else ""
        critical = "no critical findings" if not alternative["findings"] else f"critical findings ({', '.join(alternative['findings'])})"
        compared = f" vs. {original['risk_score']:.1f}" if original.get("risk_score") is not None else ""
        facts = f"{name} has a Risk Score of {alternative['risk_score']:.1f}{compared}, {critical}{wheel}."
    item = alternative["evidence"][0]
    evidence = {
        ORIGINAL_PUBLISHER: f"The package's own description points to {name}.",
        ALTERNATIVE_PUBLISHER: f"{name} describes itself as a replacement.",
        THIRD_PARTY: f"A third party ({item['source']}) says it can replace the package.",
        FORK: f"{item['source']} says it is a fork; a fork does not promise compatibility.",
    }[item["type"]]
    return f"{facts} {evidence} Before switching: verify API compatibility."


def _compare(original: Mapping, alternative: Mapping, strongest: str) -> tuple[str, str]:
    """Whether an alternative is preferable, with the ranking's rule: critical findings first."""
    if alternative["status"] != "OK" or alternative["environment_candidate"] is None:
        return NOT_PREFERABLE, "not usable on the target"
    if alternative["priority"] == scoring.CRITICAL:
        if original["priority"] == scoring.CRITICAL:
            return NOT_PREFERABLE, "it has critical findings too, so the critical risk remains"
        return NOT_PREFERABLE, "it has critical findings and the original has none"
    if original["priority"] == scoring.CRITICAL:
        better = "it has no critical findings, unlike the original"
    elif alternative["risk_score"] is None or original["risk_score"] is None:
        return TO_REVIEW, "the scores cannot be compared"
    elif alternative["risk_score"] < original["risk_score"]:
        better = f"lower Risk Score ({alternative['risk_score']:.1f} against {original['risk_score']:.1f})"
    else:
        return NOT_PREFERABLE, f"higher Risk Score ({alternative['risk_score']:.1f} against {original['risk_score']:.1f})"
    if strongest in RELIABLE:
        return RECOMMENDED, better
    return TO_REVIEW, f"{better}; the relation is only stated by a third party or as a fork"


def _drivers(assessment: Mapping) -> dict:
    """Share of each signal in the squared RMS. The largest is the main reason for the score."""
    normalized = assessment["normalized"]
    used = {k: v for k, v in normalized.items() if v is not None}
    total = sum(v * v for v in used.values())
    signals = {
        k: {
            "raw": assessment["raw"][k],
            "normalized": v,
            "share": None if v is None else (v * v / total if total else 0.0),
        }
        for k, v in normalized.items()
    }
    order = list(normalized)
    main = max(used, key=lambda k: (used[k], -order.index(k))) if total else None
    return {"main": main, "signals": signals}


def _about_self(before: str, name: str, known: Mapping) -> bool:
    """Whether the last reference in the clause before a phrase is the package itself."""
    clause = CLAUSE.split(before)[-1]
    return _last_reference(clause, name, known, exclude=None) == name


def _last_reference(clause: str, source: str, known: Mapping, exclude: str | None) -> str | None:
    """The package a clause is about: the last collected package it names, or `source` if the last
    reference is "it", "we", "this module" and the like. None if the clause names nothing."""
    references = []
    for match in re.finditer(SELF, clause, re.I):
        references.append((match.start(), source))
    for match in TOKEN.finditer(clause):
        name = canonicalize_name(match.group())
        if name == source or (len(name) >= 3 and name in known and name != exclude):
            references.append((match.start(), name))
    return max(references)[1] if references else None


def _releases(metadata: Mapping | None) -> list[Release]:
    try:
        return parse_releases((metadata or {}).get("releases"))
    except ValueError:
        return []


def _vulnerable_version(metadata: Mapping | None) -> Version | None:
    """The version PyPI describes, if it reports a vulnerability that is not withdrawn. PyPI reports
    vulnerabilities for the most recent release only."""
    records = (metadata or {}).get("vulnerabilities")
    info = (metadata or {}).get("info")
    if not isinstance(records, list) or not isinstance(info, dict):
        return None
    active = [r for r in records if isinstance(r, dict) and not r.get("withdrawn")]
    return _version(info.get("version")) if active else None


def _fixed_version(releases: list[Release], metadata: Mapping | None, rc: Version | None, target: Target) -> str | None:
    """The lowest release newer than RC that every reported vulnerability lists explicitly in `fixed_in`,
    that exists and is usable on the target. A later version is not assumed to contain a fix."""
    records = [v for v in (metadata or {}).get("vulnerabilities") or [] if isinstance(v, dict) and not v.get("withdrawn")]
    if rc is None or not records:
        return None
    listed = []
    for record in records:
        values = record.get("fixed_in")
        versions = {_version(v) for v in values if isinstance(v, str)} - {None} if isinstance(values, list) else set()
        if not versions:
            return None
        listed.append(versions)
    common = set.intersection(*listed)
    options = [r for r in releases if r.version in common and r.version > rc and r.usable_files(target)]
    return min(options, key=lambda r: r.version).name if options else None


def _wheel_upgrade(releases: list[Release], rc: Version | None, ec: Version | None, target: Target) -> str | None:
    """EC, if the requirement holds a version without a usable wheel and EC has one."""
    if rc is None or ec is None or ec <= rc:
        return None
    by_version = {r.version: r for r in releases}

    def has_wheel(version):
        release = by_version.get(version)
        return release is not None and any(f.kind == "bdist_wheel" for f in release.usable_files(target))

    return by_version[ec].name if has_wheel(ec) and not has_wheel(rc) else None


def _upper_bound(releases: list[Release], ler: Version | None, target: Target) -> str | None:
    """`requires_python` of the latest eligible release, if every one of its distributions that is not
    yanked declares an upper bound below the target. Otherwise None: no bound can be stated safely."""
    release = next((r for r in releases if r.version is not None and r.version == ler), None)
    files = [f for f in release.distributions if not f.yanked] if release else []
    if not files or any(f.requires_python is None for f in files):
        return None
    for f in files:
        spec = f.requires_python
        below = any(
            s.operator in ("<", "<=") and _version(s.version) is not None and _version(s.version) <= target.python_version
            for s in spec
        )
        if spec.contains(target.python_version, prereleases=True) or not below:
            return None
    return " | ".join(sorted({str(f.requires_python) for f in files}))


def _sentences(text: Mapping) -> list[str]:
    return [s.strip() for s in SENTENCE.split(_joined(text)) if s.strip()]


def _joined(text: Mapping) -> str:
    return "\n\n".join(v for v in (text.get("summary"), text.get("description")) if isinstance(v, str))


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()[:400]


def _python_version(sentence: str) -> str | None:
    match = PYTHON_VERSION.search(sentence)
    return (match.group(1) or match.group(2)) if match else None


def _version(value: object) -> Version | None:
    try:
        return Version(value) if isinstance(value, str) else None
    except InvalidVersion:
        return None

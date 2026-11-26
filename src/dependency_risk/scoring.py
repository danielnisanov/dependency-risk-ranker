"""Risk Score and Treatment Priority. Definitions: RISK_MODEL.md, section 12.

The Risk Score combines the normalized signals with a root mean square and equal weights. Critical findings
never change it; they only decide the Treatment Priority, which orders the packages.
"""

import math
from collections.abc import Iterable, Mapping
from pathlib import Path

from packaging.requirements import Requirement

from . import normalization, processing, snapshot
from .config import Target
from .signals import DistributionStatus, Finding, PackageSignals

LAG, AGE, DISTRIBUTION = normalization.SCORED_SIGNALS
FULL, PARTIAL, UNAVAILABLE = "FULL", "PARTIAL", "UNAVAILABLE"
CRITICAL, STANDARD = "CRITICAL", "STANDARD"
# Listed explicitly: a finding added later for information must not change the priority by itself.
CRITICAL_FINDINGS = (
    Finding.NO_ENVIRONMENT_CANDIDATE.value,
    Finding.NO_REQUIREMENT_CANDIDATE.value,
    Finding.KNOWN_VULNERABILITY.value,
)


def risk_score(lag: float | None, age: float | None, distribution: float | None) -> float | None:
    """100 x root mean square of the three normalized scores (each 0 to 1). All three are required:
    returns None if any of them is missing. Partial scores are computed by `partial_score`."""
    values = [lag, age, distribution]
    if any(v is None for v in values):
        return None
    return 100 * math.sqrt(math.fsum(v * v for v in values) / len(values))


def partial_score(age: float, distribution: float) -> float:
    """100 x root mean square of age and distribution, for a package without an environment candidate."""
    return 100 * math.sqrt(math.fsum(v * v for v in (age, distribution)) / 2)


def assess(package: PackageSignals | Mapping, statistics: Mapping) -> dict:
    """Score, coverage and priority of one package, with the raw values and normalized scores behind
    them. Nothing is filled in: a missing value is never treated as 0."""
    data = package.to_dict() if isinstance(package, PackageSignals) else dict(package)
    normalized = normalization.scores(data, statistics)
    score, coverage, reason = _score(data, normalized)
    findings = [_plain(f) for f in data.get("findings") or []]
    return {
        "name": data["name"],
        "priority": CRITICAL if set(findings) & set(CRITICAL_FINDINGS) else STANDARD,
        "risk_score": score,
        "score_coverage": coverage,
        "signals_used": f"{sum(v is not None for v in normalized.values())}/3",
        "unavailable_reason": reason,
        "findings": findings,
        "raw": {key: _plain(data.get(key)) for key in normalization.SCORED_SIGNALS},
        "normalized": normalized,
        "status": _plain(data["status"]),
        "failure": data.get("failure"),
        "latest_eligible_release": data.get("latest_eligible_release"),
        "environment_candidate": data.get("environment_candidate"),
        "requirement_candidate": data.get("requirement_candidate"),
        "vulnerability_status": _plain(data.get("vulnerability_status")),
        "vulnerabilities": data.get("vulnerabilities") or [],
    }


def rank(assessments: Iterable[dict]) -> list[dict]:
    """Critical findings first. Within a priority: scored packages by score, highest first, then
    packages without a score. Ties by normalized name. Every package is kept."""

    def key(a: dict) -> tuple:
        scored = a["risk_score"] is not None
        return (a["priority"] != CRITICAL, not scored, -a["risk_score"] if scored else 0, a["name"])

    ordered = sorted(assessments, key=key)
    return [{"rank": position, **a} for position, a in enumerate(ordered, start=1)]


def assess_requirements(
    active: snapshot.Snapshot,
    target: Target,
    directory: Path,
    requirements: Mapping[str, Requirement],
) -> list[dict]:
    """Ranked assessments for any requirements file, against the saved baseline statistics."""
    statistics = processing.load_statistics(active, target, directory)
    extracted = snapshot.extract_required(active, target, requirements)
    return rank(assess(package, statistics) for package in extracted.values())


def _score(data: Mapping, normalized: Mapping) -> tuple[float | None, str, str | None]:
    if _plain(data["status"]) != "OK":
        return None, UNAVAILABLE, f"{_plain(data['status'])}: {data.get('failure')}"
    lag, age, distribution = (normalized[k] for k in (LAG, AGE, DISTRIBUTION))
    if lag is not None and age is not None and distribution is not None:
        return risk_score(lag, age, distribution), FULL, None
    # Lag is undefined only without an environment candidate. A partial score is allowed only when
    # that absence is verified and both other scores exist. The extraction reports NO_CANDIDATE only
    # when there is certainly no candidate; the uncertainty check repeats that for other inputs.
    verified_absence = (
        lag is None
        and _plain(data[DISTRIBUTION]) == DistributionStatus.NO_CANDIDATE.value
        and not data.get("environment_candidate_uncertain")
        and age is not None
        and distribution is not None
    )
    if verified_absence:
        return partial_score(age, distribution), PARTIAL, None
    missing = ", ".join(k for k, v in normalized.items() if v is None)
    return None, UNAVAILABLE, f"missing or uncertain: {missing}"


def _plain(value: object) -> object:
    return value.value if hasattr(value, "value") else value

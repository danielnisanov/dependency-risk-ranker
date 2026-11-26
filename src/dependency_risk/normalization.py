"""Strict empirical percentiles against the baseline. Definitions: RISK_MODEL.md, section 11.

A score is the share of the baseline that is strictly better (lower). It is a relative position, not a
probability of failure. Everything here depends on the baseline only, never on a requirements file.
"""

from bisect import bisect_left
from collections.abc import Mapping

from .signals import DistributionStatus

METHOD = {"name": "strict-empirical-percentile", "version": 1}
NUMERIC_SIGNALS = ("environment_lag_days", "project_release_age_days")
STATUS_SIGNAL = "distribution_status"
# From best to worst. Each category is scored by the share of the baseline in better ones. Listed
# explicitly, so the model does not depend on the order in which the Enum is defined.
STATUS_ORDER = (
    DistributionStatus.COMPATIBLE_WHEEL.value,
    DistributionStatus.SDIST_ONLY.value,
    DistributionStatus.NO_CANDIDATE.value,
)
SCORED_SIGNALS = (*NUMERIC_SIGNALS, STATUS_SIGNAL)


def build(packages: list[Mapping]) -> dict:
    """The baseline numbers that scores need: sorted values, or counts per category."""
    collected = [p for p in packages if p["status"] == "OK"]
    result = {}
    for key in NUMERIC_SIGNALS:
        values = sorted(p[key] for p in collected if p[key] is not None)
        result[key] = {"valid": len(values), "missing": len(packages) - len(values), "values": values}
    statuses = [p[STATUS_SIGNAL] for p in collected if p[STATUS_SIGNAL] is not None]
    unknown = set(statuses) - set(STATUS_ORDER)
    if unknown:
        raise ValueError(f"unknown distribution status: {sorted(unknown)}")
    result[STATUS_SIGNAL] = {
        "valid": len(statuses),
        "missing": len(packages) - len(statuses),
        "counts": {status: statuses.count(status) for status in STATUS_ORDER},
    }
    return result


def percentile(value: float | None, sorted_values: list[float]) -> float | None:
    """Share of the baseline strictly lower than `value`. None if either is missing."""
    if value is None or not sorted_values:
        return None
    return bisect_left(sorted_values, value) / len(sorted_values)


def status_percentile(status: str | None, counts: Mapping[str, int]) -> float | None:
    """Share of the baseline in a strictly better category. None if either is missing."""
    total = sum(counts.values())
    if status is None or not total:
        return None
    if status not in STATUS_ORDER:
        raise ValueError(f"unknown distribution status: {status}")
    better = STATUS_ORDER[: STATUS_ORDER.index(status)]
    return sum(counts[s] for s in better) / total


def scores(package: Mapping, statistics: Mapping) -> dict[str, float | None]:
    """Score of each signal for one package, from its raw values. A package without valid data
    gets None, never a made-up score."""
    collected = package["status"] == "OK"
    result = {
        key: percentile(package[key] if collected else None, statistics[key]["values"])
        for key in NUMERIC_SIGNALS
    }
    status = package[STATUS_SIGNAL] if collected else None
    result[STATUS_SIGNAL] = status_percentile(status, statistics[STATUS_SIGNAL]["counts"])
    return result

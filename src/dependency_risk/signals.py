"""Signal extraction for one package. Definitions: RISK_MODEL.md, sections 3 to 7."""

from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import Enum

from packaging.specifiers import SpecifierSet
from packaging.version import InvalidVersion, Version

from .config import Target
from .versions import (
    ExtractionError,
    Rejection,
    Release,
    Selection,
    parse_releases,
    rejections,
    select,
)


class ExtractionStatus(str, Enum):
    OK = "OK"
    COLLECTION_FAILED = "COLLECTION_FAILED"
    EXTRACTION_FAILED = "EXTRACTION_FAILED"


class DistributionStatus(str, Enum):
    """Listed in increasing severity. The numerical contribution is not decided."""

    COMPATIBLE_WHEEL = "COMPATIBLE_WHEEL"
    SDIST_ONLY = "SDIST_ONLY"
    NO_CANDIDATE = "NO_CANDIDATE"


class PythonMetadata(str, Enum):
    DECLARED_COMPATIBLE = "DECLARED_COMPATIBLE"
    UNSPECIFIED = "UNSPECIFIED"
    INVALID = "INVALID"


class VulnerabilityStatus(str, Enum):
    REPORTED = "REPORTED"
    NONE_REPORTED = "NONE_REPORTED"
    UNKNOWN = "UNKNOWN"


class Finding(str, Enum):
    NO_ENVIRONMENT_CANDIDATE = "NO_ENVIRONMENT_CANDIDATE"
    NO_REQUIREMENT_CANDIDATE = "NO_REQUIREMENT_CANDIDATE"
    KNOWN_VULNERABILITY = "KNOWN_VULNERABILITY"


@dataclass(frozen=True)
class RejectedRelease:
    version: str
    date: str | None
    reasons: list[Rejection]


@dataclass(frozen=True)
class PackageSignals:
    name: str
    status: ExtractionStatus
    failure: str | None = None

    # Reference versions
    latest_eligible_release: str | None = None
    environment_candidate: str | None = None
    environment_candidate_uncertain: bool = False
    requirement_candidate: str | None = None
    requirement_candidate_uncertain: bool = False

    # Signals used for scoring. They never depend on the requirement.
    environment_lag_days: int | None = None
    distribution_status: DistributionStatus | None = None
    project_release_age_days: int | None = None
    yanked_releases: int | None = None
    releases_with_distributions: int | None = None
    yanked_ratio: float | None = None

    # Critical findings
    findings: list[Finding] = field(default_factory=list)
    vulnerability_status: VulnerabilityStatus | None = None
    vulnerabilities: list[list[str]] = field(default_factory=list)

    # Context
    requirement_lag_days: int | None = None
    rejected_releases: list[RejectedRelease] = field(default_factory=list)
    python_metadata: PythonMetadata | None = None
    issues: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def collection_failed(name: str, reason: str) -> PackageSignals:
    return PackageSignals(name, ExtractionStatus.COLLECTION_FAILED, failure=reason)


def extract(
    name: str,
    metadata: object,
    target: Target,
    reference_time: datetime,
    specifier: SpecifierSet | None = None,
) -> PackageSignals:
    """`specifier` is None for baseline packages. Use an empty SpecifierSet for `six` and the like."""
    if reference_time.tzinfo is None:
        raise ValueError("reference_time must have a time zone")
    try:
        return _extract(name, metadata, target, reference_time, specifier)
    except ExtractionError as error:
        return PackageSignals(name, ExtractionStatus.EXTRACTION_FAILED, failure=str(error))


def _extract(
    name: str,
    metadata: object,
    target: Target,
    reference_time: datetime,
    specifier: SpecifierSet | None,
) -> PackageSignals:
    if not isinstance(metadata, dict):
        raise ExtractionError("metadata: not an object")
    releases = parse_releases(metadata.get("releases"))
    chosen = select(releases, target, specifier)
    # Context and findings describe the version that matters: RC with a requirement, EC without.
    if specifier is None:
        candidate, uncertain = chosen.ec, chosen.ec_uncertain
    else:
        candidate, uncertain = chosen.rc, chosen.rc_uncertain
    certain_candidate = None if uncertain else candidate

    issues = _release_issues(releases)
    vulnerability_status, vulnerabilities = _vulnerabilities(metadata, certain_candidate, issues)
    countable = [r for r in releases if r.distributions]
    yanked = [r for r in countable if r.yanked]
    return PackageSignals(
        name=name,
        status=ExtractionStatus.OK,
        latest_eligible_release=_name(chosen.ler),
        environment_candidate=_name(chosen.ec),
        environment_candidate_uncertain=chosen.ec_uncertain,
        requirement_candidate=_name(chosen.rc),
        requirement_candidate_uncertain=chosen.rc_uncertain,
        environment_lag_days=None if chosen.ec_uncertain else _lag(chosen.ler, chosen.ec),
        distribution_status=_distribution_status(chosen, target),
        project_release_age_days=_project_age(releases, reference_time),
        yanked_releases=len(yanked),
        releases_with_distributions=len(countable),
        yanked_ratio=len(yanked) / len(countable) if countable else None,
        findings=_findings(chosen, specifier, vulnerability_status),
        vulnerability_status=vulnerability_status,
        vulnerabilities=vulnerabilities,
        requirement_lag_days=(
            None if chosen.ec_uncertain or chosen.rc_uncertain else _lag(chosen.ec, chosen.rc)
        ),
        rejected_releases=[
            RejectedRelease(r.name, r.date.date().isoformat() if r.date else None, reasons)
            for r, reasons in rejections(releases, candidate, target, specifier)
        ],
        python_metadata=_python_metadata(certain_candidate, target),
        issues=issues,
    )


def _name(release: Release | None) -> str | None:
    return release.name if release else None


def _lag(newer: Release | None, older: Release | None) -> int | None:
    if newer is None or older is None:
        return None
    return max(0, (newer.date - older.date).days)


def _distribution_status(chosen: Selection, target: Target) -> DistributionStatus | None:
    if chosen.ec is None:
        return None if chosen.ec_uncertain else DistributionStatus.NO_CANDIDATE
    if any(f.kind == "bdist_wheel" for f in chosen.ec.usable_files(target)):
        return DistributionStatus.COMPATIBLE_WHEEL
    # An unreadable wheel might have been compatible, so "sdist only" cannot be claimed.
    if chosen.ec_uncertain or chosen.ec.has_unreadable_wheel(target):
        return None
    return DistributionStatus.SDIST_ONLY


def _project_age(releases: list[Release], reference_time: datetime) -> int | None:
    latest = max((r.date for r in releases if r.files), default=None)
    if latest is None:
        return None
    if latest > reference_time:
        raise ExtractionError("a release is newer than the reference time")
    return (reference_time - latest).days


def _findings(
    chosen: Selection, specifier: SpecifierSet | None, vulnerability: VulnerabilityStatus
) -> list[Finding]:
    found = []
    if chosen.ec is None and not chosen.ec_uncertain:
        found.append(Finding.NO_ENVIRONMENT_CANDIDATE)
    elif specifier is not None and chosen.rc is None and not chosen.rc_uncertain:
        found.append(Finding.NO_REQUIREMENT_CANDIDATE)
    if vulnerability is VulnerabilityStatus.REPORTED:
        found.append(Finding.KNOWN_VULNERABILITY)
    return found


def _vulnerabilities(
    metadata: dict, candidate: Release | None, issues: list[str]
) -> tuple[VulnerabilityStatus, list[list[str]]]:
    """Malformed data is reported and never hides a valid record."""
    records = metadata.get("vulnerabilities")
    if not isinstance(records, list):
        issues.append("vulnerabilities: missing or not a list")
        return VulnerabilityStatus.UNKNOWN, []
    valid = [record for record in records if _is_valid_record(record)]
    if len(valid) < len(records):
        issues.append(f"vulnerabilities: {len(records) - len(valid)} malformed records")
    described = _described_version(metadata)
    if described is None:
        issues.append("info.version: missing or invalid")
    if candidate is None or candidate.version != described:
        return VulnerabilityStatus.UNKNOWN, []
    groups = _merge_aliases(valid)
    if groups:
        return VulnerabilityStatus.REPORTED, groups
    if len(valid) < len(records):
        return VulnerabilityStatus.UNKNOWN, []
    return VulnerabilityStatus.NONE_REPORTED, []


def _described_version(metadata: dict) -> Version | None:
    """The version the vulnerability records describe."""
    try:
        return Version(metadata["info"]["version"])
    except (KeyError, TypeError, InvalidVersion):
        return None


def _merge_aliases(records: list[dict]) -> list[list[str]]:
    """Ids of each distinct vulnerability. Records that share an id or alias are one."""
    groups: list[set[str]] = []
    for record in records:
        if record.get("withdrawn"):
            continue
        ids = {record["id"], *(record.get("aliases") or [])}
        overlapping = [g for g in groups if g & ids]
        groups = [g for g in groups if not g & ids]
        groups.append(ids.union(*overlapping))
    return sorted(sorted(g) for g in groups)


def _is_valid_record(record: object) -> bool:
    if not isinstance(record, dict):
        return False
    aliases, withdrawn = record.get("aliases"), record.get("withdrawn")
    ids = [record.get("id"), *(aliases if isinstance(aliases, list) else [])]
    return (
        (aliases is None or isinstance(aliases, list))
        and (withdrawn is None or isinstance(withdrawn, str))
        and all(isinstance(i, str) and i.strip() for i in ids)
    )


def _python_metadata(candidate: Release | None, target: Target) -> PythonMetadata | None:
    if candidate is None:
        return None
    files = candidate.usable_files(target)
    if any(f.requires_python_invalid for f in files):
        return PythonMetadata.INVALID
    if any(f.requires_python is None for f in files):
        return PythonMetadata.UNSPECIFIED
    return PythonMetadata.DECLARED_COMPATIBLE


def _release_issues(releases: list[Release]) -> list[str]:
    files = [f for r in releases for f in r.distributions]
    counts = {
        "invalid version strings": sum(r.version is None for r in releases),
        "invalid requires_python values": sum(f.requires_python_invalid for f in files),
        "unreadable wheel filenames": sum(f.kind == "bdist_wheel" and f.tags is None for f in files),
    }
    issues = [f"{count} {what}" for what, count in counts.items() if count]
    for release in releases:
        if len(release.raw_versions) > 1:
            issues.append(f"equivalent versions merged: {', '.join(release.raw_versions)}")
    return issues

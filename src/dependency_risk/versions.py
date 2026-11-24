"""Release parsing and selection of LER, EC and RC. Definitions: RISK_MODEL.md, sections 1 and 2."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum

from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.tags import Tag
from packaging.utils import InvalidWheelFilename, parse_wheel_filename
from packaging.version import InvalidVersion, Version

from .config import Target


class ExtractionError(ValueError):
    """Required metadata is missing or malformed. Never a statement about compatibility."""


class Rejection(str, Enum):
    YANKED = "YANKED"
    PYTHON_EXCLUDED = "PYTHON_EXCLUDED"
    NO_MATCHING_WHEEL = "NO_MATCHING_WHEEL"
    INVALID_WHEEL_NAME = "INVALID_WHEEL_NAME"
    NO_DISTRIBUTION = "NO_DISTRIBUTION"
    PRE_RELEASE = "PRE_RELEASE"
    REQUIREMENT = "REQUIREMENT"


@dataclass(frozen=True)
class File:
    filename: str
    kind: str
    uploaded: datetime
    yanked: bool
    requires_python: SpecifierSet | None  # None: not declared, or invalid
    requires_python_invalid: bool
    tags: frozenset[Tag] | None  # None: not a wheel, or an unreadable wheel filename

    def rejection(self, target: Target) -> Rejection | None:
        """Why this distribution is not usable on the target, or None if it is."""
        if self.yanked:
            return Rejection.YANKED
        if self.requires_python is not None and not self.requires_python.contains(
            target.python_version, prereleases=True
        ):
            return Rejection.PYTHON_EXCLUDED
        if self.kind == "sdist":
            return None
        if self.tags is None:
            return Rejection.INVALID_WHEEL_NAME
        return None if self.tags & target.wheel_tags else Rejection.NO_MATCHING_WHEEL


@dataclass(frozen=True)
class Release:
    """One logical release. Version strings that are equal under PEP 440 share one release."""

    name: str
    version: Version | None  # None: not a valid PEP 440 version
    raw_versions: tuple[str, ...]
    files: tuple[File, ...]

    @property
    def date(self) -> datetime | None:
        return min((f.uploaded for f in self.files), default=None)

    @property
    def distributions(self) -> list[File]:
        return [f for f in self.files if f.kind in ("sdist", "bdist_wheel")]

    @property
    def yanked(self) -> bool:
        return bool(self.distributions) and all(f.yanked for f in self.distributions)

    @property
    def eligible(self) -> bool:
        return self.version is not None and any(not f.yanked for f in self.distributions)

    @property
    def preference(self) -> tuple[bool, Version]:
        """Stable releases first, then the highest version."""
        return (not self.version.is_prerelease, self.version)

    def usable_files(self, target: Target) -> list[File]:
        return [f for f in self.distributions if f.rejection(target) is None]

    def has_unreadable_wheel(self, target: Target) -> bool:
        """A wheel that might be usable, but its filename cannot be read."""
        return any(f.rejection(target) is Rejection.INVALID_WHEEL_NAME for f in self.distributions)


@dataclass(frozen=True)
class Selection:
    ler: Release | None
    ec: Release | None
    rc: Release | None  # also None when there is no requirement
    # A preferred release (any release, if none was chosen) might be usable, but its wheel
    # filename is unreadable.
    ec_uncertain: bool
    rc_uncertain: bool


def parse_releases(data: object) -> list[Release]:
    if not isinstance(data, dict):
        raise ExtractionError("releases: missing or not an object")
    groups: dict[Version | str, list[str]] = {}
    for raw_version in sorted(data):
        groups.setdefault(_parse_version(raw_version) or raw_version, []).append(raw_version)
    return [_parse_release(raw_versions, data) for raw_versions in groups.values()]


def select(releases: list[Release], target: Target, specifier: SpecifierSet | None) -> Selection:
    """`specifier` is None for baseline packages, which have no requirement."""

    def satisfying(release: Release) -> bool:
        return specifier is not None and specifier.contains(release.version, prereleases=True)

    ler = _best(releases, lambda r: True)
    ec, ec_uncertain = _candidate(releases, target, lambda r: True)
    rc, rc_uncertain = _candidate(releases, target, satisfying)
    return Selection(ler, ec, rc, ec_uncertain, rc_uncertain)


def rejections(
    releases: list[Release],
    chosen: Release | None,
    target: Target,
    specifier: SpecifierSet | None = None,
) -> list[tuple[Release, list[Rejection]]]:
    """Higher versions than `chosen`, and stable releases if it is a pre-release, with reasons."""

    def passed_over(release: Release) -> bool:
        if release.version is None:
            return False
        if chosen is None or release.version > chosen.version:
            return True
        return release.preference > chosen.preference

    result = []
    for release in sorted(filter(passed_over, releases), key=lambda r: r.version, reverse=True):
        reasons: set[Rejection] = set()
        if not release.distributions:
            reasons.add(Rejection.NO_DISTRIBUTION)
        elif not release.usable_files(target):
            reasons.update(f.rejection(target) for f in release.distributions)
        if chosen and release.preference < chosen.preference:
            reasons.add(Rejection.PRE_RELEASE)
        if specifier is not None and not specifier.contains(release.version, prereleases=True):
            reasons.add(Rejection.REQUIREMENT)
        result.append((release, sorted(reasons)))
    return result


def _candidate(
    releases: list[Release], target: Target, condition: Callable[[Release], bool]
) -> tuple[Release | None, bool]:
    chosen = _best(releases, lambda r: condition(r) and r.usable_files(target))
    uncertain = any(
        r.has_unreadable_wheel(target)
        for r in releases
        if r.eligible and condition(r)
        if chosen is None or r.preference > chosen.preference
    )
    return chosen, uncertain


def _best(releases: list[Release], condition: Callable[[Release], object]) -> Release | None:
    matches = [r for r in releases if r.eligible and condition(r)]
    return max(matches, key=lambda r: r.preference, default=None)


def _parse_version(raw_version: str) -> Version | None:
    try:
        return Version(raw_version)
    except InvalidVersion:
        return None


def _parse_release(raw_versions: list[str], data: dict) -> Release:
    files = []
    for raw_version in raw_versions:
        if not isinstance(data[raw_version], list):
            raise ExtractionError(f"release {raw_version}: files are not a list")
        files += [_parse_file(raw_version, file) for file in data[raw_version]]
    version = _parse_version(raw_versions[0])
    return Release(
        name=str(version) if version else raw_versions[0],
        version=version,
        raw_versions=tuple(raw_versions),
        files=tuple(sorted(files, key=lambda f: (f.uploaded, f.filename))),
    )


def _parse_file(raw_version: str, data: object) -> File:
    where = f"release {raw_version}"
    if not isinstance(data, dict):
        raise ExtractionError(f"{where}: file is not an object")
    for key, kind in (("filename", str), ("packagetype", str), ("yanked", bool)):
        if not isinstance(data.get(key), kind):
            raise ExtractionError(f"{where}: {key} is missing or malformed")
    specifier, invalid = _parse_requires_python(data.get("requires_python"))
    return File(
        filename=data["filename"],
        kind=data["packagetype"],
        uploaded=_parse_time(where, data.get("upload_time_iso_8601")),
        yanked=data["yanked"],
        requires_python=specifier,
        requires_python_invalid=invalid,
        tags=_parse_tags(data["filename"]) if data["packagetype"] == "bdist_wheel" else None,
    )


def _parse_requires_python(value: object) -> tuple[SpecifierSet | None, bool]:
    if value is None or value == "":
        return None, False
    if not isinstance(value, str):
        return None, True
    try:
        return SpecifierSet(value), False
    except InvalidSpecifier:
        return None, True


def _parse_time(where: str, value: object) -> datetime:
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError) as error:
        raise ExtractionError(f"{where}: upload time is missing or malformed") from error
    if parsed.tzinfo is None:
        raise ExtractionError(f"{where}: upload time has no time zone")
    return parsed.astimezone(timezone.utc)


def _parse_tags(filename: str) -> frozenset[Tag] | None:
    try:
        return parse_wheel_filename(filename)[3]
    except (InvalidWheelFilename, InvalidVersion):
        return None

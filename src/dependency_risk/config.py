"""Input files: the target environment with the wheel tags it accepts, and the requirements.

The target comes from the config file. The machine running the tool never matters, so ABIs and
platforms are always passed to `packaging` explicitly.
"""

import json
import re
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

from packaging.requirements import InvalidRequirement, Requirement
from packaging.tags import Tag, compatible_tags, cpython_tags
from packaging.utils import canonicalize_name
from packaging.version import Version

# The only environment the tag rules below are written for.
SUPPORTED = {
    "python_implementation": "CPython",
    "operating_system": "linux",
    "architecture": "x86_64",
    "libc": "glibc",
}
OLDEST_PYTHON = (3, 8)  # Older CPython ABI tags have an "m" suffix.
OLDEST_GLIBC_MINOR = 5  # The oldest glibc a manylinux wheel for x86_64 can target (PEP 600).
LEGACY_MANYLINUX = {5: "manylinux1", 12: "manylinux2010", 17: "manylinux2014"}


class ConfigError(ValueError):
    """An input file is missing, malformed or unsupported."""


@dataclass(frozen=True)
class Target:
    python: tuple[int, int, int]
    glibc: tuple[int, int]
    architecture: str

    @cached_property
    def python_version(self) -> Version:
        return Version("{}.{}.{}".format(*self.python))

    @cached_property
    def wheel_tags(self) -> frozenset[Tag]:
        minor = self.python[:2]
        interpreter = "cp{}{}".format(*minor)
        platforms = self._platforms()
        return frozenset(
            [
                *cpython_tags(minor, abis=[interpreter], platforms=platforms),
                *compatible_tags(minor, interpreter=interpreter, platforms=platforms),
            ]
        )

    def _platforms(self) -> list[str]:
        major, newest = self.glibc
        platforms = []
        for minor in range(newest, OLDEST_GLIBC_MINOR - 1, -1):
            platforms.append(f"manylinux_{major}_{minor}_{self.architecture}")
            if minor in LEGACY_MANYLINUX:
                platforms.append(f"{LEGACY_MANYLINUX[minor]}_{self.architecture}")
        # The plain Linux tag states no glibc version, so accepting it does not prove compatibility.
        return [*platforms, f"linux_{self.architecture}"]


def load_target(path: str | Path) -> Target:
    try:
        values = json.loads(Path(path).read_text(encoding="utf-8"))["target_environment"]
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ConfigError(f"cannot read target environment from {path}: {error!r}") from error
    return parse_target(values)


def parse_target(values: object) -> Target:
    if not isinstance(values, dict):
        raise ConfigError("target_environment must be an object")
    for key, expected in SUPPORTED.items():
        if values.get(key) != expected:
            raise ConfigError(f"{key}: expected {expected!r}, got {values.get(key)!r}")
    python = _numbers("python_version", values.get("python_version"), count=3)
    glibc = _numbers("libc_version", values.get("libc_version"), count=2)
    if python[0] != 3 or python[:2] < OLDEST_PYTHON:
        raise ConfigError("python_version: Python 3.8 or newer is required")
    if glibc[0] != 2 or glibc[1] < OLDEST_GLIBC_MINOR:
        raise ConfigError(f"libc_version: 2.{OLDEST_GLIBC_MINOR} or newer is required")
    return Target(python, glibc, values["architecture"])


def parse_requirements(text: str) -> dict[str, Requirement]:
    """Requirements by normalized name. Only plain `name` or `name<specifier>` lines."""
    result = {}
    for line in text.splitlines():
        line = re.sub(r"(^|\s)#.*", "", line).strip()
        if not line:
            continue
        try:
            requirement = Requirement(line)
        except InvalidRequirement as error:
            raise ConfigError(f"requirements: cannot read {line!r}") from error
        if requirement.url or requirement.marker or requirement.extras:
            raise ConfigError(f"requirements: URLs, markers and extras are not supported: {line!r}")
        name = canonicalize_name(requirement.name)
        if name in result:
            raise ConfigError(f"requirements: {name} is listed twice")
        result[name] = requirement
    if not result:
        raise ConfigError("requirements: no packages")
    return result


def _numbers(key: str, value: object, count: int) -> tuple[int, ...]:
    """Plain dotted numbers only: no pre, dev or post release, epoch or local version."""
    pattern = r"\.".join(["(?:0|[1-9][0-9]*)"] * count)
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        raise ConfigError(f"{key}: expected {count} dot-separated numbers, got {value!r}")
    return tuple(int(part) for part in value.split("."))

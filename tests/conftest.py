from datetime import datetime, timezone
from pathlib import Path

import pytest

from dependency_risk.config import load_target

REFERENCE = datetime(2026, 11, 24, 12, 10, tzinfo=timezone.utc)


@pytest.fixture(scope="session")
def target():
    return load_target(Path(__file__).parent.parent / "config" / "target.json")


def wheel(tags="py3-none-any", date="2025-01-01", version="1.0", **overrides):
    return _file(f"pkg-{version}-{tags}.whl", "bdist_wheel", date, overrides)


def sdist(date="2025-01-01", version="1.0", **overrides):
    return _file(f"pkg-{version}.tar.gz", "sdist", date, overrides)


def package(releases, version="1.0", **overrides):
    data = {"info": {"version": version}, "releases": releases, "vulnerabilities": []}
    return {**data, **overrides}


def _file(filename, kind, date, overrides):
    return {
        "filename": filename,
        "packagetype": kind,
        "requires_python": None,
        "upload_time_iso_8601": f"{date}T00:00:00.000000Z",
        "yanked": False,
        **overrides,
    }

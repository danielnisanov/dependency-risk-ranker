"""Immutable snapshots: built once from a run, checked, then only read."""

import gzip
import hashlib
import json
import os
import shutil
from collections.abc import Callable, Collection, Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet

from . import fetch
from .config import Target
from .fetch import COMPLETE, PARTIAL, InvalidResponse, RunError
from .signals import PackageSignals, collection_failed, extract

SCHEMA_VERSION = 1

# More than the current model reads, so that it can change without fetching again. Personal details,
# descriptions and file digests are left out; they remain in the local raw data.
INFO_FIELDS = (
    "name", "version", "requires_python", "requires_dist", "classifiers", "provides_extra",
    "yanked", "yanked_reason", "project_urls", "license_expression",
)
FILE_FIELDS = (
    "filename", "packagetype", "requires_python", "upload_time_iso_8601", "yanked",
    "yanked_reason", "size",
)
VULNERABILITY_FIELDS = ("id", "aliases", "withdrawn", "fixed_in")


class SnapshotError(Exception):
    """The snapshot is missing, damaged, inconsistent or of an unknown format."""


@dataclass(frozen=True)
class Snapshot:
    path: Path
    manifest: dict
    baseline: tuple[str, ...]

    @property
    def reference_time(self) -> datetime:
        return datetime.fromisoformat(self.manifest["reference_time"])

    @property
    def absent(self) -> dict[str, str]:
        """Why each requested package is not in the snapshot."""
        reasons = {name: "not attempted" for name in self.manifest["not_attempted"]}
        return reasons | {f["name"]: f["reason"] for f in self.manifest["failures"]}

    def packages(self) -> Iterator[tuple[str, dict]]:
        """Name and metadata of each collected package, one at a time to save memory."""
        with gzip.open(self.path / "packages.jsonl.gz", "rb") as lines:
            for line in lines:
                record = json.loads(line)
                yield record["name"], record["metadata"]


def finalize(work: Path, destination: Path, raw_archive: Path, allow_partial: bool = False) -> Path:
    """Saves the snapshot of a run, then moves its raw data to `raw_archive`.

    What was collected is decided by the files themselves, not by the recorded state. Calling this
    again after a failed move only repeats the move.
    """
    run = fetch.read_run(work)
    path = destination / run["snapshot_id"] if run["snapshot_id"] else None
    if path is None or not path.exists():
        path = _save(work, run, destination, raw_archive, allow_partial)
    elif load(path).manifest["started_at"] != run["started_at"]:
        raise RunError(f"{path} belongs to another run")
    try:
        raw_archive.mkdir(parents=True, exist_ok=True)
        os.rename(work, raw_archive / path.name)
    except OSError as error:
        raise RunError(
            f"{path} was saved, but its raw data could not be moved ({error}): "
            "use --finalize-partial to try again"
        ) from error
    return path


def load(path: Path) -> Snapshot:
    """Checks the files against the manifest, and the manifest against itself."""
    try:
        manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
        baseline = (path / "baseline.json").read_bytes()
        if manifest["schema_version"] != SCHEMA_VERSION:
            raise SnapshotError(f"unknown schema version {manifest['schema_version']}")
        if hashlib.sha256(baseline).hexdigest() != manifest["baseline_sha256"]:
            raise SnapshotError("baseline.json does not match the manifest")
        reference_time = datetime.fromisoformat(manifest["reference_time"])
        digest, collected = hashlib.sha256(), []
        with gzip.open(path / "packages.jsonl.gz", "rb") as lines:
            for line in lines:
                digest.update(line)
                record = json.loads(line)
                fetch.check_package(record["metadata"], record["name"])
                if datetime.fromisoformat(record["fetched_at"]) > reference_time:
                    raise SnapshotError(f"{record['name']} is newer than the reference time")
                collected.append(record["name"])
        if digest.hexdigest() != manifest["packages_sha256"]:
            raise SnapshotError("packages.jsonl.gz does not match the manifest")
        names = [row["name"] for row in json.loads(baseline)]
        _check_consistency(manifest, names, collected)
    except (OSError, EOFError, ValueError, KeyError, TypeError) as error:
        raise SnapshotError(f"cannot read snapshot {path}: {error!r}") from error
    return Snapshot(path, manifest, tuple(names))


def extract_baseline(
    snapshot: Snapshot, target: Target, report: Callable[[str], object] = print
) -> dict[str, PackageSignals]:
    """Signals of every baseline package, by rank. They do not depend on any requirement."""
    wanted = set(snapshot.baseline)
    found = {}
    for name, metadata in snapshot.packages():
        if name in wanted:
            found[name] = extract(name, metadata, target, snapshot.reference_time)
            if len(found) % 500 == 0:
                report(f"{len(found)} of {len(wanted)} extracted")
    return _in_order(snapshot, snapshot.baseline, found)


def extract_required(
    snapshot: Snapshot, target: Target, requirements: dict[str, Requirement]
) -> dict[str, PackageSignals]:
    """Signals of the required packages, for the versions their requirements allow."""
    found = {}
    for name, metadata in snapshot.packages():
        if name in requirements:
            specifier = requirements[name].specifier
            found[name] = extract(name, metadata, target, snapshot.reference_time, specifier)
    return _in_order(snapshot, requirements, found)


def _in_order(
    snapshot: Snapshot, names: Iterable[str], found: dict[str, PackageSignals]
) -> dict[str, PackageSignals]:
    """Nothing is made up for a package that was not collected."""
    absent = snapshot.absent
    return {
        name: found.get(name) or collection_failed(name, absent.get(name, "not in the snapshot"))
        for name in names
    }


def compact(response: dict) -> dict:
    """Keeps the chosen fields exactly as they are. Missing, empty and malformed stay different."""
    result = _pick(response, ("info", "last_serial", "releases", "vulnerabilities"))
    if "info" in result:
        result["info"] = _pick(result["info"], INFO_FIELDS)
    if isinstance(result.get("releases"), dict):
        result["releases"] = {
            version: _pick_each(files, FILE_FIELDS) for version, files in result["releases"].items()
        }
    if "vulnerabilities" in result:
        result["vulnerabilities"] = _pick_each(result["vulnerabilities"], VULNERABILITY_FIELDS)
    return result


def _pick(value: object, fields: tuple[str, ...]) -> object:
    return {f: value[f] for f in fields if f in value} if isinstance(value, dict) else value


def _pick_each(values: object, fields: tuple[str, ...]) -> object:
    return [_pick(v, fields) for v in values] if isinstance(values, list) else values


def _save(
    work: Path, run: dict, destination: Path, raw_archive: Path, allow_partial: bool
) -> Path:
    building = destination / ".building"
    shutil.rmtree(building, ignore_errors=True)
    building.mkdir(parents=True)
    try:
        fetched_at, damaged, packages_sha256 = _write_packages(
            building / "packages.jsonl.gz", work, run["packages"]
        )
        absent = [name for name in run["packages"] if name not in fetched_at]
        if absent and not allow_partial:
            raise RunError(
                f"{len(absent)} of {len(run['packages'])} packages are missing or damaged: "
                "use --resume or --finalize-partial"
            )
        if not fetched_at:
            raise RunError("nothing was collected")
        # A run that was killed has no finish time, or one from before its last downloads.
        times = [*fetched_at.values(), *filter(None, [run["finished_at"]])]
        reference_time = max(map(datetime.fromisoformat, times))
        path = destination / reference_time.strftime("%Y%m%dT%H%M%SZ")
        if path.exists() or (raw_archive / path.name).exists():
            raise RunError(f"{path} or its raw data already exists and is never overwritten")

        baseline = json.dumps(run["baseline"], indent=1).encode()
        (building / "baseline.json").write_bytes(baseline)
        manifest = _manifest(run, path.name, reference_time, absent, damaged) | {
            "packages_sha256": packages_sha256,
            "baseline_sha256": hashlib.sha256(baseline).hexdigest(),
        }
        (building / "manifest.json").write_bytes(json.dumps(manifest, indent=1).encode())
        load(building)
        fetch.write_run(work, {**run, "snapshot_id": path.name})
        os.rename(building, path)
    finally:
        shutil.rmtree(building, ignore_errors=True)
    return path


def _write_packages(
    path: Path, work: Path, names: list[str]
) -> tuple[dict[str, str], set[str], str]:
    """Download time of each package that was written, the damaged ones, and the checksum."""
    fetched_at, damaged, digest = {}, set(), hashlib.sha256()
    with open(path, "wb") as file, gzip.GzipFile("", "wb", 9, file, mtime=0) as out:
        for name in names:
            try:
                record = fetch.read_raw(work, name)
            except FileNotFoundError:
                continue
            except InvalidResponse:
                damaged.add(name)
                continue
            fetched_at[name] = record["fetched_at"]
            line = json.dumps(
                {
                    "name": name,
                    "fetched_at": record["fetched_at"],
                    "metadata": compact(record["response"]),
                },
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
            digest.update(line + b"\n")
            out.write(line + b"\n")
    return fetched_at, damaged, digest.hexdigest()


def _manifest(
    run: dict, snapshot_id: str, reference_time: datetime, absent: list[str], damaged: set[str]
) -> dict:
    baseline = [row["name"] for row in run["baseline"]]
    failures = {}
    for name in absent:
        if name in damaged:
            failures[name] = {"reason": "damaged local file", "attempts": None}
        elif name in run["failures"]:
            failures[name] = run["failures"][name]
    not_attempted = [name for name in absent if name not in failures]
    absence = (set(failures), set(not_attempted))
    return {
        "schema_version": SCHEMA_VERSION,
        "snapshot_id": snapshot_id,
        "status": PARTIAL if absent else COMPLETE,
        "trial": run["trial"],
        "started_at": run["started_at"],
        "reference_time": reference_time.isoformat(),
        "package_source": fetch.PACKAGE_URL,
        "baseline_source": run["baseline_source"],
        "requirements_sha256": run["requirements_sha256"],
        "targets": run["targets"],
        "coverage": {
            "all": _coverage(run["packages"], *absence),
            "baseline": _coverage(baseline, *absence),
            "targets": _coverage(run["targets"], *absence),
        },
        "failures": [
            {
                "name": name,
                **failure,
                "in_baseline": name in baseline,
                "is_target": name in run["targets"],
            }
            for name, failure in failures.items()
        ],
        "not_attempted": not_attempted,
    }


def _coverage(names: Collection[str], failed: set[str], not_attempted: set[str]) -> dict:
    counts = {
        "requested": len(names),
        "failed": sum(name in failed for name in names),
        "not_attempted": sum(name in not_attempted for name in names),
    }
    collected = counts["requested"] - counts["failed"] - counts["not_attempted"]
    return {**counts, "collected": collected, "ratio": collected / len(names) if names else None}


def _check_consistency(manifest: dict, baseline: list[str], collected: list[str]) -> None:
    failed = [f["name"] for f in manifest["failures"]]
    not_attempted = manifest["not_attempted"]
    requested = collected + failed + not_attempted
    listed = {*baseline, *manifest["targets"]}
    absence = (set(failed), set(not_attempted))
    status = COMPLETE if len(collected) == len(requested) else PARTIAL
    checks = {
        "packages are listed more than once": len(set(requested)) < len(requested),
        "packages are not sorted": collected != sorted(collected),
        "the baseline has duplicates": len(set(baseline)) < len(baseline),
        "the baseline has the wrong size": (
            not manifest["trial"] and len(baseline) != fetch.BASELINE_SIZE
        ),
        "requested packages do not match the lists": (
            not listed <= set(requested) or (not manifest["trial"] and listed != set(requested))
        ),
        "the status is wrong": manifest["status"] != status,
        "the coverage is wrong": manifest["coverage"]
        != {
            "all": _coverage(requested, *absence),
            "baseline": _coverage(baseline, *absence),
            "targets": _coverage(manifest["targets"], *absence),
        },
    }
    problems = [problem for problem, found in checks.items() if found]
    if problems:
        raise SnapshotError(f"inconsistent snapshot: {', '.join(problems)}")

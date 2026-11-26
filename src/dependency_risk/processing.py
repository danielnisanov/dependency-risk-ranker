"""Baseline signals and statistics: computed once per snapshot, saved, and checked before every reuse.

`statistics.json` is built from the saved signals alone, so it never needs a new extraction.
`recommendation_metadata.json.gz` holds the summary and description of every collected package, taken from
the raw responses of the same collection. Recommendations read it; the risk model never does.
`run_info.json` holds what changes with every run (when, how long). It is kept apart, so the other
files stay the same for the same inputs.
"""

import gzip
import hashlib
import json
import time
from collections.abc import Callable
from importlib.metadata import version
from pathlib import Path

from . import config, normalization, signals, versions
from .config import SUPPORTED, Target
from . import fetch
from .fetch import utc_now, write_atomically
from .signals import PackageSignals
from .snapshot import Snapshot, extract_baseline

SCHEMA_VERSION = 1
BASELINE_FILE = "baseline_signals.json"
RUN_INFO_FILE = "run_info.json"
STATISTICS_FILE = "statistics.json"
RECOMMENDATION_FILE = "recommendation_metadata.json.gz"
TEXT_FIELDS = ("summary", "description")
# A change in any of these can change the signals.
EXTRACTION_MODULES = (config, versions, signals)
# Only needed for packages with a requirement, which are extracted when they are scored.
OMITTED_FIELDS = (
    "requirement_candidate",
    "requirement_candidate_uncertain",
    "requirement_lag_days",
    "rejected_releases",
)


class ProcessedError(Exception):
    """The processed data is missing, damaged, or was made from something else."""


def process(
    snapshot: Snapshot,
    target: Target,
    directory: Path,
    report: Callable[[str], object] = print,
) -> None:
    """Signals, then statistics. Each is computed only if its saved file does not fit."""
    process_baseline(snapshot, target, directory, report)
    process_statistics(snapshot, target, directory, report)


def process_recommendation_metadata(
    snapshot: Snapshot,
    raw: Path,
    directory: Path,
    report: Callable[[str], object] = print,
) -> Path | None:
    """Builds the texts from the raw responses of the same collection, unless a valid file exists.
    Without those raw responses it builds nothing; recommendations then report the texts as missing."""
    path = directory / RECOMMENDATION_FILE
    try:
        load_recommendation_metadata(snapshot, directory)
    except ProcessedError as error:
        if not raw.exists():
            report(f"recommendation texts cannot be built: no raw data in {raw} ({error})")
            return None
        report(f"building recommendation texts ({error})")
    else:
        report(f"recommendation texts are up to date, nothing was saved ({path})")
        return path
    packages = {}
    for name, fetched_at in _collected(snapshot):
        record = fetch.read_raw(raw, name)
        if record["fetched_at"] != fetched_at:
            raise ProcessedError(f"{raw} is from another collection than the snapshot ({name})")
        info = record["response"].get("info") or {}
        packages[name] = {k: info.get(k) if isinstance(info.get(k), str) else None for k in TEXT_FIELDS}
    data = {
        "schema_version": SCHEMA_VERSION,
        "provenance": _recommendation_provenance(snapshot),
        "texts_sha256": _checksum(packages),
        "packages": packages,
    }
    text = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
    directory.mkdir(parents=True, exist_ok=True)
    write_atomically(path, gzip.compress(text, 9, mtime=0))
    load_recommendation_metadata(snapshot, directory)
    report(f"saved {path}")
    return path


def load_recommendation_metadata(snapshot: Snapshot, directory: Path) -> dict[str, dict]:
    """Summary and description per collected package, if the file belongs to this snapshot."""
    try:
        data = json.loads(gzip.decompress((directory / RECOMMENDATION_FILE).read_bytes()))
        if data["schema_version"] != SCHEMA_VERSION:
            raise ProcessedError("unknown schema version")
        expected = _recommendation_provenance(snapshot)
        changed = [key for key in expected if data["provenance"].get(key) != expected[key]]
        if changed:
            raise ProcessedError(f"recommendation texts made from another {', '.join(changed)}")
        packages = data["packages"]
        if _checksum(packages) != data["texts_sha256"]:
            raise ProcessedError("the recommendation texts do not match their checksum")
        # Every requested package (baseline and requirements) that is not absent; checked by packages_sha256.
        expected_names = (set(snapshot.baseline) | set(snapshot.manifest["targets"])) - set(snapshot.absent)
        if not isinstance(packages, dict) or set(packages) != expected_names:
            raise ProcessedError("the recommendation texts do not match the collected packages")
        for name, record in packages.items():
            if not isinstance(record, dict) or set(record) != set(TEXT_FIELDS):
                raise ProcessedError(f"recommendation texts of {name} have another structure")
            if any(value is not None and not isinstance(value, str) for value in record.values()):
                raise ProcessedError(f"recommendation texts of {name} are not text")
    except FileNotFoundError as error:
        raise ProcessedError("recommendation texts not built yet") from error
    except (OSError, EOFError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise ProcessedError(f"damaged recommendation texts: {error!r}") from error
    return packages


def process_statistics(
    snapshot: Snapshot,
    target: Target,
    directory: Path,
    report: Callable[[str], object] = print,
) -> Path:
    """Builds the statistics from valid saved signals. The signals are never extracted again here."""
    path = directory / STATISTICS_FILE
    packages = load_baseline(snapshot, target, directory)
    try:
        load_statistics(snapshot, target, directory)
    except ProcessedError as error:
        report(f"building statistics ({error})")
    else:
        report(f"statistics are up to date, nothing was saved ({path})")
        return path
    statistics = normalization.build(packages)
    data = {
        "schema_version": SCHEMA_VERSION,
        "provenance": _statistics_provenance(packages),
        "statistics_sha256": _checksum(statistics),
        "signals": statistics,
    }
    write_atomically(path, _statistics_json(data).encode())
    load_statistics(snapshot, target, directory)
    report(f"saved {path}")
    return path


def load_statistics(snapshot: Snapshot, target: Target, directory: Path) -> dict:
    """Statistics per scored signal, if they were built from the current valid signals with the
    current method."""
    packages = load_baseline(snapshot, target, directory)
    try:
        data = json.loads((directory / STATISTICS_FILE).read_text(encoding="utf-8"))
        if data["schema_version"] != SCHEMA_VERSION:
            raise ProcessedError("unknown schema version")
        expected = _statistics_provenance(packages)
        changed = [key for key in expected if data["provenance"].get(key) != expected[key]]
        if changed:
            raise ProcessedError(f"statistics made from another {', '.join(changed)}")
        if _checksum(data["signals"]) != data["statistics_sha256"]:
            raise ProcessedError("the statistics do not match their checksum")
        if data["signals"] != normalization.build(packages):
            raise ProcessedError("the statistics do not match the signals")
    except FileNotFoundError as error:
        raise ProcessedError("statistics not built yet") from error
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise ProcessedError(f"damaged statistics file: {error!r}") from error
    return data["signals"]


def process_baseline(
    snapshot: Snapshot,
    target: Target,
    directory: Path,
    report: Callable[[str], object] = print,
) -> Path:
    """Computes the signals unless valid ones exist. They can always be computed again, so a file
    that does not fit is replaced."""
    path = directory / BASELINE_FILE
    try:
        load_baseline(snapshot, target, directory)
    except ProcessedError as error:
        report(f"computing baseline signals ({error})")
    else:
        info = run_info(directory)
        when = f", processed {info['processed_at']}" if info else ""
        report(f"baseline signals are up to date, nothing was saved ({path}{when})")
        return path
    started = time.monotonic()
    extracted = extract_baseline(snapshot, target, report)
    packages = [
        {"rank": rank, **_record(package)}
        for rank, package in enumerate(extracted.values(), start=1)
    ]
    data = {
        "schema_version": SCHEMA_VERSION,
        "provenance": provenance(snapshot, target),
        "signals_sha256": _checksum(packages),
        "packages": packages,
    }
    directory.mkdir(parents=True, exist_ok=True)
    write_atomically(path, (json.dumps(data, indent=2) + "\n").encode())
    load_baseline(snapshot, target, directory)
    seconds = round(time.monotonic() - started, 1)
    info = {
        "processed_at": utc_now().isoformat(),
        "duration_seconds": seconds,
        "packages": len(packages),
        "extracted": sum(p["status"] == "OK" for p in packages),
        "snapshot_id": snapshot.manifest["snapshot_id"],
        "signals_sha256": data["signals_sha256"],
    }
    write_atomically(directory / RUN_INFO_FILE, (json.dumps(info, indent=2) + "\n").encode())
    report(f"saved {path} in {seconds} seconds")
    return path


def load_baseline(snapshot: Snapshot, target: Target, directory: Path) -> list[dict]:
    """Signals by rank, if they fit the snapshot, the target and the current extraction code."""
    path = directory / BASELINE_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data["schema_version"] != SCHEMA_VERSION:
            raise ProcessedError("unknown schema version")
        expected = provenance(snapshot, target)
        changed = [key for key in expected if data["provenance"].get(key) != expected[key]]
        if changed:
            raise ProcessedError(f"made from another {', '.join(changed)}")
        if _checksum(data["packages"]) != data["signals_sha256"]:
            raise ProcessedError("the signals do not match their checksum")
        if [p["name"] for p in data["packages"]] != list(snapshot.baseline):
            raise ProcessedError("the packages do not match the baseline")
    except FileNotFoundError as error:
        raise ProcessedError("not computed yet") from error
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise ProcessedError(f"damaged file: {error!r}") from error
    return data["packages"]


def run_info(directory: Path) -> dict | None:
    """When and how the saved signals were computed, or None if unknown. Information that does not
    belong to the saved signals file is never shown."""
    try:
        info = json.loads((directory / RUN_INFO_FILE).read_text(encoding="utf-8"))
        signals = json.loads((directory / BASELINE_FILE).read_text(encoding="utf-8"))
        return info if info["signals_sha256"] == signals["signals_sha256"] else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def provenance(snapshot: Snapshot, target: Target) -> dict:
    """Everything the signals depend on."""
    keys = ("snapshot_id", "status", "reference_time", "packages_sha256", "baseline_sha256")
    return {
        **{key: snapshot.manifest[key] for key in keys},
        "coverage": snapshot.manifest["coverage"]["baseline"],
        "target_environment": {
            **SUPPORTED,
            "python_version": str(target.python_version),
            "libc_version": "{}.{}".format(*target.glibc),
        },
        "extraction_sha256": _extraction_checksum(),
        "packaging_version": version("packaging"),
    }


def _recommendation_provenance(snapshot: Snapshot) -> dict:
    keys = ("snapshot_id", "packages_sha256", "reference_time")
    return {key: snapshot.manifest[key] for key in keys}


def _collected(snapshot: Snapshot):
    """Name and download time of each collected package, in snapshot order."""
    with gzip.open(snapshot.path / "packages.jsonl.gz", "rb") as lines:
        for line in lines:
            record = json.loads(line)
            yield record["name"], record["fetched_at"]


def _statistics_provenance(packages: list[dict]) -> dict:
    return {"signals_sha256": _checksum(packages), "method": normalization.METHOD}


def _statistics_json(data: dict) -> str:
    """Formatted JSON, with each list of values on one line so the file stays readable."""
    lists = {}
    for key, entry in data["signals"].items():
        if "values" in entry:
            lists[key] = json.dumps(entry["values"], separators=(",", ":"))
            entry = {**entry, "values": f"@{key}@"}
        data = {**data, "signals": {**data["signals"], key: entry}}
    text = json.dumps(data, indent=2) + "\n"
    for key, values in lists.items():
        text = text.replace(f'"@{key}@"', values)
    return text


def _record(package: PackageSignals) -> dict:
    return {k: v for k, v in package.to_dict().items() if k not in OMITTED_FIELDS}


def _extraction_checksum() -> str:
    digest = hashlib.sha256()
    for module in EXTRACTION_MODULES:
        # Git may change line endings, which does not change the code.
        digest.update(Path(module.__file__).read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()


def _checksum(packages: list[dict]) -> str:
    text = json.dumps(packages, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()

"""Collects PyPI metadata into a resumable local run. Snapshots are built from it when it ends.

The limits below are operational. They never affect a risk score.
"""

import gzip
import hashlib
import http.client
import json
import os
import shutil
import threading
import zlib
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from packaging.utils import InvalidName, canonicalize_name

from .config import parse_requirements

BASELINE_URL = "https://hugovk.github.io/top-pypi-packages/top-pypi-packages.min.json"
PACKAGE_URL = "https://pypi.org/pypi/{name}/json"
BASELINE_SIZE = 5000

WORKERS = 8
TIMEOUT_SECONDS = 30
MAX_ATTEMPTS = 5
MAX_RETRY_AFTER_SECONDS = 60
MAX_CONSECUTIVE_FAILURES = 20
RESUME_LIMIT = timedelta(hours=24)
TRANSIENT_CLIENT_ERRORS = (408, 425, 429)
NOT_FOUND = (404, 410)

# Run states. A finalized snapshot is COMPLETE or PARTIAL.
IN_PROGRESS, COMPLETE, PARTIAL = "IN_PROGRESS", "COMPLETE", "PARTIAL"


class RunError(Exception):
    """The requested operation does not fit the state of the run."""


class InvalidResponse(Exception):
    """The server answered, but not with usable data."""


class FetchError(Exception):
    """One URL failed for good: a permanent HTTP error, or every attempt was used."""

    def __init__(self, reason: str, attempts: int, not_found: bool = False):
        super().__init__(reason)
        self.reason, self.attempts, self.not_found = reason, attempts, not_found


class CollectionStopped(Exception):
    """The whole collection must stop. It can be resumed later."""


def open_url(url: str) -> tuple[bytes, str]:
    """Body and final URL. The default User-Agent is kept, so no personal details are sent."""
    with urlopen(Request(url, headers={"Accept-Encoding": "gzip"}), timeout=TIMEOUT_SECONDS) as r:
        body, final_url = r.read(), r.geturl()
        if r.headers.get("Content-Encoding") == "gzip":
            body = gzip.decompress(body)
    if urlsplit(final_url).scheme != urlsplit(url).scheme:
        raise InvalidResponse("redirected to another scheme")
    return body, final_url


class Client:
    """Retries one URL. Workers share the client, and `not_before` is the latest moment any of them
    was asked to wait for."""

    def __init__(
        self,
        open_url: Callable[[str], tuple[bytes, str]] = open_url,
        sleep: Callable[[float], object] | None = None,
    ):
        self._open_url = open_url
        self._cancelled = threading.Event()
        self._sleep = sleep or self._cancelled.wait
        self._lock = threading.Lock()
        self.not_before: datetime | None = None

    def cancel(self) -> None:
        self._cancelled.set()

    def get(self, url: str, parse: Callable[[bytes], object]) -> tuple[object, str]:
        for attempt in range(1, MAX_ATTEMPTS + 1):
            self._wait_for_pause()
            if self._cancelled.is_set():
                raise CollectionStopped("cancelled")
            retry_after = None
            try:
                body, final_url = self._open_url(url)
                return parse(body), final_url
            except HTTPError as error:
                reason = f"HTTP {error.code}"
                if error.code < 500 and error.code not in TRANSIENT_CLIENT_ERRORS:
                    raise FetchError(reason, attempt, error.code in NOT_FOUND) from error
                retry_after = _retry_after_seconds(error.headers.get("Retry-After"))
            except InvalidResponse as error:
                reason = f"invalid response: {error}"
            except (OSError, EOFError, http.client.HTTPException, zlib.error) as error:
                reason = f"network: {type(error).__name__}"
            if retry_after is not None:
                self._postpone(retry_after)
                if retry_after > MAX_RETRY_AFTER_SECONDS:
                    raise CollectionStopped(
                        f"{reason}: the server asked to wait {retry_after:.0f} seconds"
                    )
            if attempt < MAX_ATTEMPTS:
                self._sleep(2 ** (attempt - 1))
        raise FetchError(reason, MAX_ATTEMPTS)

    def _postpone(self, seconds: float) -> None:
        until = utc_now() + timedelta(seconds=seconds)
        with self._lock:
            if self.not_before is None or until > self.not_before:
                self.not_before = until

    def _wait_for_pause(self) -> None:
        while not self._cancelled.is_set():
            with self._lock:
                until = self.not_before
            remaining = (until - utc_now()).total_seconds() if until else 0
            if remaining <= 0:
                return
            self._sleep(remaining)


def start(
    work: Path, requirements: Path, client: Client, packages: list[str] | None = None
) -> None:
    """Freezes the package lists. `packages` limits a trial run."""
    if work.exists():
        raise RunError(f"a run already exists in {work}: use --resume or --restart")
    text = requirements.read_text(encoding="utf-8")
    targets = {name: str(r) for name, r in parse_requirements(text).items()}
    started_at = utc_now()
    listing, final_url = client.get(BASELINE_URL, _parse_baseline)
    baseline = listing["packages"]
    if packages is not None:
        wanted = _normalize(packages)
        baseline = [row for row in baseline if row["name"] in wanted]
        targets = {name: r for name, r in targets.items() if name in wanted}
    else:
        wanted = {row["name"] for row in baseline} | set(targets)
    work.mkdir(parents=True)
    write_run(
        work,
        {
            "status": IN_PROGRESS,
            "trial": packages is not None,
            "started_at": started_at.isoformat(),
            "finished_at": None,
            "not_before": None,
            "snapshot_id": None,
            "requirements_sha256": _sha256(text),
            "baseline_source": {
                "url": BASELINE_URL,
                "final_url": final_url,
                "last_update": listing["last_update"],
                "sha256": listing["sha256"],
            },
            "targets": targets,
            "baseline": baseline,
            "packages": sorted(wanted),
            "failures": {},
        },
    )


def check_resumable(work: Path, requirements: Path, packages: list[str] | None = None) -> None:
    run = read_run(work)
    if run["snapshot_id"]:
        raise RunError("its snapshot is already being saved: use --finalize-partial to finish")
    if utc_now() - datetime.fromisoformat(run["started_at"]) > RESUME_LIMIT:
        raise RunError("the run started over 24 hours ago: use --finalize-partial or --restart")
    check_wait(run)
    if _sha256(requirements.read_text(encoding="utf-8")) != run["requirements_sha256"]:
        raise RunError(f"{requirements} changed since the run started: use --restart")
    if packages is not None and _normalize(packages) != set(run["packages"]):
        raise RunError("--packages differs from the run: use --restart")


def check_wait(run: dict) -> None:
    if run["not_before"] and utc_now() < datetime.fromisoformat(run["not_before"]):
        raise RunError(f"the server asked to wait until {run['not_before']}")


def collect(work: Path, client: Client, report: Callable[[str], object] = print) -> str:
    """Downloads everything that is missing or damaged, and returns the state of the run."""
    run = read_run(work)
    missing = []
    for name in run["packages"]:
        try:
            read_raw(work, name)
        except FileNotFoundError:
            missing.append(name)
        except InvalidResponse:
            report(f"damaged file, downloading again: {name}")
            raw_path(work, name).unlink()
            missing.append(name)
    total = len(run["packages"])
    report(f"{total - len(missing)} of {total} already collected")

    new_failures, stopped = _download(work, missing, client, report)
    absent = [name for name in missing if not raw_path(work, name).exists()]
    # A failure from an earlier pass still counts if a stop prevented another try.
    known = {**run["failures"], **new_failures}
    failures = {name: known[name] for name in absent if name in known}
    if len(failures) < len(absent):
        status = IN_PROGRESS
    else:
        status = PARTIAL if failures else COMPLETE
    if missing or run["finished_at"] is None:
        run["finished_at"] = utc_now().isoformat()
    until = client.not_before if absent else None
    run.update(
        status=status, failures=failures, not_before=until.isoformat() if until else None
    )
    write_run(work, run)
    if stopped:
        report(f"stopped: {stopped}")
    report(
        f"{status}: {total - len(absent)} collected, {len(failures)} failed, "
        f"{len(absent) - len(failures)} not attempted, {total} requested"
    )
    return status


def count_collected(work: Path) -> int:
    return sum(1 for _ in (work / "raw").glob("_*.json.gz"))


def discard(work: Path) -> None:
    shutil.rmtree(work)


def read_run(work: Path) -> dict:
    try:
        return json.loads((work / "run.json").read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise RunError(f"there is no run in {work}") from error
    except ValueError as error:
        raise RunError(f"{work / 'run.json'} is damaged: use --restart") from error


def raw_path(work: Path, name: str) -> Path:
    # The underscore avoids file names that Windows reserves, such as "con" or "aux".
    return work / "raw" / f"_{name}.json.gz"


def read_raw(work: Path, name: str) -> dict:
    """The stored response, checked again so that a damaged file is never used."""
    data = raw_path(work, name).read_bytes()
    try:
        record = json.loads(gzip.decompress(data))
        datetime.fromisoformat(record["fetched_at"])
        check_package(record["response"], name)
    except (OSError, EOFError, zlib.error, ValueError, KeyError, TypeError) as error:
        raise InvalidResponse(f"damaged file for {name}") from error
    return record


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def write_atomically(path: Path, data: bytes) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(data)
    os.replace(temporary, path)


def _download(
    work: Path, names: list[str], client: Client, report: Callable[[str], object]
) -> tuple[dict[str, dict], CollectionStopped | None]:
    """Consecutive failures are counted in the order results arrive, once per package: after its last
    retry, or at once for a permanent error. A success or a "not found" answer resets the count,
    because the server is clearly responding."""
    (work / "raw").mkdir(exist_ok=True)
    failures: dict[str, dict] = {}
    stopped: CollectionStopped | None = None
    consecutive = finished = 0
    queue = iter(names)
    pending: dict[Future, str] = {}
    executor = ThreadPoolExecutor(WORKERS)
    try:
        while True:
            # Only as many as there are workers, so that a stop takes effect at once.
            while stopped is None and len(pending) < WORKERS:
                name = next(queue, None)
                if name is None:
                    break
                pending[executor.submit(_collect_one, work, name, client)] = name
            if not pending:
                break
            # The timeout lets Windows deliver Ctrl+C while waiting.
            done, _ = wait(pending, timeout=1, return_when=FIRST_COMPLETED)
            for future in sorted(done, key=pending.__getitem__):
                name = pending.pop(future)
                finished += 1
                try:
                    future.result()
                    consecutive = 0
                except FetchError as error:
                    failures[name] = {"reason": error.reason, "attempts": error.attempts}
                    consecutive = 0 if error.not_found else consecutive + 1
                except CollectionStopped as error:
                    stopped = stopped or error
                if consecutive >= MAX_CONSECUTIVE_FAILURES and stopped is None:
                    stopped = CollectionStopped(f"{consecutive} consecutive failures")
                if finished % 250 == 0:
                    report(f"{finished} of {len(names)} processed")
            if stopped:
                client.cancel()
    except KeyboardInterrupt:
        stopped = CollectionStopped("interrupted")
    finally:
        client.cancel()
        executor.shutdown(wait=True)
    return failures, stopped


def _collect_one(work: Path, name: str, client: Client) -> None:
    response, _ = client.get(PACKAGE_URL.format(name=name), lambda body: _parse_package(body, name))
    record = {"fetched_at": utc_now().isoformat(), "response": response}
    write_atomically(raw_path(work, name), gzip.compress(json.dumps(record).encode()))


def _parse_json(body: bytes) -> object:
    try:
        return json.loads(body)
    except ValueError as error:
        raise InvalidResponse("not JSON") from error


def _parse_package(body: bytes, name: str) -> dict:
    response = _parse_json(body)
    try:
        check_package(response, name)
    except (KeyError, TypeError, ValueError) as error:
        raise InvalidResponse("not the requested package") from error
    return response


def check_package(response: dict, name: str) -> None:
    if canonicalize_name(response["info"]["name"]) != name:
        raise ValueError("another package")


def _parse_baseline(body: bytes) -> dict:
    data = _parse_json(body)
    try:
        rows = data["rows"][:BASELINE_SIZE]
        packages = [
            {
                "rank": rank,
                "name": canonicalize_name(row["project"], validate=True),
                "project": row["project"],
                "downloads": row["download_count"],
            }
            for rank, row in enumerate(rows, start=1)
        ]
        downloads = [p["downloads"] for p in packages]
        in_order = downloads == sorted(downloads, reverse=True)
    except (KeyError, TypeError, InvalidName) as error:
        raise InvalidResponse("malformed package list") from error
    if len({p["name"] for p in packages}) != BASELINE_SIZE:
        raise InvalidResponse(f"the list does not start with {BASELINE_SIZE} unique packages")
    if not in_order:
        raise InvalidResponse("the list is not ordered by downloads")
    return {
        "packages": packages,
        "last_update": data.get("last_update"),
        "sha256": hashlib.sha256(body).hexdigest(),
    }


def _retry_after_seconds(value: str | None) -> float | None:
    """Seconds or an HTTP date. An unreadable value is ignored."""
    if value is None:
        return None
    try:
        return max(0.0, float(int(value)))
    except ValueError:
        pass
    try:
        return max(0.0, (parsedate_to_datetime(value) - utc_now()).total_seconds())
    except (TypeError, ValueError):
        return None


def _normalize(names: list[str]) -> set[str]:
    try:
        return {canonicalize_name(name.strip(), validate=True) for name in names}
    except InvalidName as error:
        raise RunError(f"not a package name: {error}") from error


def write_run(work: Path, run: dict) -> None:
    write_atomically(work / "run.json", json.dumps(run, indent=1).encode())


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()

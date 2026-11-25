"""Command line. Run `python -m dependency_risk fetch --help`."""

import argparse
import sys
from pathlib import Path

from . import fetch, snapshot
from .config import ConfigError

REQUIREMENTS = Path("requirements.txt")
CACHE = Path("data/.cache")
# New snapshots wait here; the active one is in data/prepared/snapshot.
SNAPSHOTS = CACHE / "staging"
EXPECTED_ERRORS = (
    ConfigError,
    fetch.CollectionStopped,
    fetch.FetchError,
    fetch.InvalidResponse,
    fetch.RunError,
    snapshot.SnapshotError,
    OSError,
)


def main(arguments: list[str] | None = None) -> int:
    args = _parser().parse_args(arguments)
    try:
        return _fetch(args)
    except EXPECTED_ERRORS as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="dependency_risk")
    command = parser.add_subparsers(dest="command", required=True).add_parser(
        "fetch", help="collect PyPI metadata and save a snapshot"
    )
    command.add_argument(
        "--packages", help="trial run on these comma-separated packages; kept in data/.cache/trials"
    )
    mode = command.add_mutually_exclusive_group()
    mode.add_argument("--resume", action="store_true", help="continue an unfinished run")
    mode.add_argument("--restart", action="store_true", help="delete the unfinished run, after confirmation")
    mode.add_argument(
        "--finalize-partial",
        action="store_true",
        help="save what was collected, also from a stopped run; requests nothing",
    )
    return parser


def _fetch(args: argparse.Namespace) -> int:
    packages = args.packages.split(",") if args.packages else None
    if packages is None:
        work, destination, raw = CACHE / "fetch", SNAPSHOTS, CACHE / "raw"
    else:
        work, destination, raw = CACHE / "trial", CACHE / "trials", CACHE / "trials-raw"

    if not args.finalize_partial:
        client = fetch.Client()
        if args.resume:
            fetch.check_resumable(work, REQUIREMENTS, packages)
        else:
            if args.restart and work.exists() and not _discard(work):
                return 1
            fetch.start(work, REQUIREMENTS, client, packages)
        status = fetch.collect(work, client)
        if status != fetch.COMPLETE:
            print("Use --resume to try the missing packages, or --finalize-partial to save the rest.")
            return 1
    path = snapshot.finalize(work, destination, raw, allow_partial=args.finalize_partial)
    print(f"saved {path}")
    return 0


def _discard(work: Path) -> bool:
    """Deletes the open run if the user confirms and the server did not ask to wait."""
    try:
        run = fetch.read_run(work)
    except fetch.RunError:
        pass  # missing or damaged: deleting it is the only way on
    else:
        fetch.check_wait(run)
    count = fetch.count_collected(work)
    try:
        answer = input(f"Delete the open run in {work}, with {count} collected packages? [yes/no] ")
    except EOFError:
        answer = ""
    if answer.strip().lower() != "yes":
        print("Nothing was deleted.")
        return False
    fetch.discard(work)
    return True

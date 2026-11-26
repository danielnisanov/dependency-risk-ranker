"""Command line. Run `python -m dependency_risk --help`."""

import argparse
import sys
from pathlib import Path

from . import fetch, processing, report, snapshot
from .config import ConfigError, load_target, parse_requirements

REQUIREMENTS = Path("requirements.txt")
TARGET = Path("config/target.json")
CACHE = Path("data/.cache")
# The active Prepared Baseline: the snapshot and everything computed from it.
PREPARED = Path("data/prepared")
RESULTS = Path("data/results")
# New snapshots wait here. Replacing the active one comes with the full refresh (planned).
STAGING = CACHE / "staging"
EXPECTED_ERRORS = (
    ConfigError,
    fetch.CollectionStopped,
    fetch.FetchError,
    fetch.InvalidResponse,
    fetch.RunError,
    processing.ProcessedError,
    snapshot.SnapshotError,
    OSError,
)


def main(arguments: list[str] | None = None) -> int:
    args = _parser().parse_args(arguments)
    try:
        return args.run(args)
    except EXPECTED_ERRORS as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="dependency_risk")
    commands = parser.add_subparsers(dest="command", required=True)

    command = commands.add_parser("fetch", help="collect PyPI metadata and save a snapshot")
    command.set_defaults(run=_fetch)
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

    command = commands.add_parser(
        "process", help="compute the signals and statistics of the active baseline"
    )
    command.set_defaults(run=_process)

    command = commands.add_parser("score", help="rank a requirements file and write the report; offline")
    command.set_defaults(run=_score)
    command.add_argument("--requirements", type=Path, default=REQUIREMENTS, help="default: requirements.txt")
    command.add_argument("--output", type=Path, default=RESULTS, help="default: data/results")
    return parser


def _score(args: argparse.Namespace) -> int:
    target = load_target(TARGET)
    data = snapshot.load(PREPARED / "snapshot")
    requirements = parse_requirements(args.requirements.read_text(encoding="utf-8"))
    result = report.analyze(data, target, PREPARED / "processed", args.requirements, requirements)
    print(report.terminal(result, report.write(result, args.output)))
    return 0


def _process(args: argparse.Namespace) -> int:
    target = load_target(TARGET)
    data = snapshot.load(PREPARED / "snapshot")
    manifest = data.manifest
    coverage = manifest["coverage"]["baseline"]
    print(
        f"snapshot {manifest['snapshot_id']} ({manifest['status']}): "
        f"{coverage['collected']} of {coverage['requested']} baseline packages"
    )
    processing.process(data, target, PREPARED / "processed")
    raw = CACHE / "raw" / manifest["snapshot_id"]
    processing.process_recommendation_metadata(data, raw, PREPARED / "processed")
    return 0


def _fetch(args: argparse.Namespace) -> int:
    packages = args.packages.split(",") if args.packages else None
    if packages is None:
        work, destination, raw = CACHE / "fetch", STAGING, CACHE / "raw"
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
    if packages is None:
        print(f"It is not active. The active baseline in {PREPARED} is unchanged.")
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

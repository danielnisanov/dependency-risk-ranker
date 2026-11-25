import gzip
import hashlib
import json
import os
import re
import shutil
from datetime import datetime

import pytest
from packaging.specifiers import SpecifierSet

from conftest import REFERENCE, package, sdist, wheel
from dependency_risk import fetch, snapshot
from dependency_risk.config import parse_requirements
from dependency_risk.fetch import Client, RunError
from dependency_risk.signals import extract
from dependency_risk.snapshot import SnapshotError, compact
from test_fetch import FakeWeb, NAMES, http_error, response
from test_real_packages import PACKAGES

REQUIREMENTS = "beta>=1.0\ndelta\n"


@pytest.fixture
def collect(tmp_path, monkeypatch):
    """Collects the four packages. Keyword arguments replace answers."""
    monkeypatch.setattr(fetch, "BASELINE_SIZE", len(NAMES))

    def _collect(folder="one", workers=8, **answers):
        monkeypatch.setattr(fetch, "WORKERS", workers)
        web = FakeWeb()
        web.set("delta", response("delta"))
        for name, answer in answers.items():
            web.set(name, answer)
        root = tmp_path / folder
        root.mkdir()
        (root / "requirements.txt").write_text(REQUIREMENTS)
        client = Client(web.open, sleep=lambda seconds: None)
        fetch.start(root / "work", root / "requirements.txt", client)
        fetch.collect(root / "work", client, report=lambda line: None)
        return root

    return _collect


def finalize(root, allow_partial=False):
    return snapshot.finalize(root / "work", root / "snapshots", root / "raw", allow_partial)


@pytest.fixture
def build(collect):
    return lambda *args, allow_partial=False, **kw: finalize(collect(*args, **kw), allow_partial)


def coverage(requested, collected, failed=0, not_attempted=0):
    return {
        "requested": requested,
        "collected": collected,
        "failed": failed,
        "not_attempted": not_attempted,
        "ratio": collected / requested,
    }


class TestFinalize:
    def test_manifest(self, build):
        manifest = snapshot.load(build()).manifest
        assert manifest["status"] == "COMPLETE"
        assert manifest["trial"] is False
        assert manifest["started_at"] <= manifest["reference_time"]
        assert manifest["targets"] == {"beta": "beta>=1.0", "delta": "delta"}
        assert manifest["baseline_source"]["last_update"] == "2026-11-01"
        assert manifest["coverage"]["all"] == coverage(4, 4)
        assert manifest["failures"] == manifest["not_attempted"] == []

    def test_reference_time_is_after_every_download(self, build):
        path = build()
        lines = gzip.decompress((path / "packages.jsonl.gz").read_bytes()).splitlines()
        loaded = snapshot.load(path)
        assert loaded.reference_time.utcoffset().total_seconds() == 0
        for line in lines:
            fetched_at = datetime.fromisoformat(json.loads(line)["fetched_at"])
            assert fetched_at <= loaded.reference_time

    def test_packages_are_sorted_whatever_the_download_order(self, build):
        for folder, workers in (("a", 1), ("b", 8)):
            names = [name for name, _ in snapshot.load(build(folder, workers)).packages()]
            assert names == ["alpha", "beta", "delta", "gamma"]

    def test_partial_must_be_allowed(self, build):
        with pytest.raises(RunError):
            build(alpha=http_error(404))

    def test_partial_records_failures_and_coverage(self, build):
        loaded = snapshot.load(build(allow_partial=True, beta=http_error(404)))
        assert loaded.manifest["status"] == "PARTIAL"
        assert loaded.baseline == ("alpha", "beta", "gamma")
        assert loaded.manifest["failures"] == [
            {
                "name": "beta",
                "reason": "HTTP 404",
                "attempts": 1,
                "in_baseline": True,
                "is_target": True,
            }
        ]
        assert loaded.manifest["coverage"] == {
            "all": coverage(4, 3, failed=1),
            "baseline": coverage(3, 2, failed=1),
            "targets": coverage(2, 1, failed=1),
        }

    def test_a_stopped_run_separates_failed_from_not_attempted(self, collect, monkeypatch):
        monkeypatch.setattr(fetch, "MAX_CONSECUTIVE_FAILURES", 1)
        root = collect(workers=1, beta=http_error(403))
        assert fetch.read_run(root / "work")["status"] == "IN_PROGRESS"
        with pytest.raises(RunError, match="3 of 4"):
            finalize(root)
        loaded = snapshot.load(finalize(root, allow_partial=True))
        assert loaded.manifest["status"] == "PARTIAL"
        assert [f["name"] for f in loaded.manifest["failures"]] == ["beta"]
        assert loaded.manifest["not_attempted"] == ["delta", "gamma"]
        assert loaded.manifest["coverage"] == {
            "all": coverage(4, 1, 1, 2),
            "baseline": coverage(3, 1, 1, 1),
            "targets": coverage(2, 0, 1, 1),
        }
        assert loaded.absent == {"beta": "HTTP 403", "delta": "not attempted", "gamma": "not attempted"}

    def test_a_killed_run_can_be_finalized(self, collect):
        """Nothing was recorded after the start, and some files were written."""
        root = collect()
        run = fetch.read_run(root / "work")
        fetch.write_run(root / "work", {**run, "status": "IN_PROGRESS", "finished_at": None})
        fetch.raw_path(root / "work", "gamma").unlink()
        loaded = snapshot.load(finalize(root, allow_partial=True))
        assert loaded.manifest["not_attempted"] == ["gamma"]
        fetched = [fetch.read_raw(root / "raw" / loaded.path.name, n)["fetched_at"] for n in ("alpha", "beta", "delta")]
        assert loaded.manifest["reference_time"] == max(fetched)

    def test_a_run_without_any_package_cannot_be_finalized(self, collect):
        root = collect()
        for file in (root / "work" / "raw").iterdir():
            file.unlink()
        with pytest.raises(RunError, match="nothing was collected"):
            finalize(root, allow_partial=True)
        assert list((root / "snapshots").iterdir()) == []

    def test_files_decide_not_the_recorded_state(self, collect):
        """A run recorded as complete, with one file damaged and one lost since."""
        root = collect()
        fetch.raw_path(root / "work", "alpha").write_bytes(b"x")
        fetch.raw_path(root / "work", "gamma").unlink()
        with pytest.raises(RunError, match="2 of 4"):
            finalize(root)
        loaded = snapshot.load(finalize(root, allow_partial=True))
        assert loaded.manifest["status"] == "PARTIAL"
        assert loaded.absent == {"alpha": "damaged local file", "gamma": "not attempted"}
        assert [name for name, _ in loaded.packages()] == ["beta", "delta"]

    def test_a_recorded_failure_does_not_hide_a_valid_file(self, collect):
        root = collect()
        run = fetch.read_run(root / "work")
        failures = {"alpha": {"reason": "HTTP 500", "attempts": 5}}
        fetch.write_run(root / "work", {**run, "status": "PARTIAL", "failures": failures})
        assert snapshot.load(finalize(root)).manifest["status"] == "COMPLETE"

    def test_snapshots_are_never_overwritten(self, collect):
        root = collect()
        run = fetch.read_run(root / "work")
        path = finalize(root)
        before = {f.name: f.read_bytes() for f in path.iterdir()}
        shutil.copytree(root / "raw" / path.name, root / "work")
        fetch.write_run(root / "work", {**run, "started_at": "2020-01-01T00:00:00+00:00"})
        with pytest.raises(RunError, match="never overwritten"):
            finalize(root)
        fetch.write_run(root / "work", {**run, "started_at": "2020", "snapshot_id": path.name})
        with pytest.raises(RunError, match="another run"):
            finalize(root)
        assert {f.name: f.read_bytes() for f in path.iterdir()} == before

    @pytest.mark.parametrize("partial", [False, True])
    def test_a_failed_move_of_the_raw_data_can_be_repeated(self, collect, monkeypatch, partial):
        answers = {"alpha": http_error(404)} if partial else {}
        root, real = collect(**answers), os.rename

        def locked(source, target):
            if source == root / "work":
                raise PermissionError("locked")
            real(source, target)

        monkeypatch.setattr(snapshot.os, "rename", locked)
        with pytest.raises(RunError, match="--finalize-partial"):
            finalize(root, allow_partial=partial)
        (path,) = (root / "snapshots").iterdir()
        before = {f.name: f.read_bytes() for f in path.iterdir()}
        with pytest.raises(RunError, match="being saved"):
            fetch.check_resumable(root / "work", root / "requirements.txt")

        monkeypatch.setattr(snapshot.os, "rename", real)
        assert finalize(root, allow_partial=True) == path
        assert {f.name: f.read_bytes() for f in path.iterdir()} == before
        assert not (root / "work").exists()
        assert fetch.read_raw(root / "raw" / path.name, "beta")

    def test_a_failed_save_can_be_repeated(self, collect, monkeypatch):
        root, real = collect(), os.rename
        monkeypatch.setattr(snapshot.os, "rename", lambda *a: (_ for _ in ()).throw(PermissionError()))
        with pytest.raises(OSError):
            finalize(root)
        assert list((root / "snapshots").iterdir()) == []
        monkeypatch.setattr(snapshot.os, "rename", real)
        assert snapshot.load(finalize(root, allow_partial=True)).manifest["status"] == "COMPLETE"

    def test_raw_data_is_kept_apart(self, build):
        path = build()
        raw = path.parent.parent / "raw" / path.name
        assert fetch.read_raw(raw, "alpha")["response"]["info"]["name"] == "alpha"
        assert not (path.parent.parent / "work").exists()

    def test_only_the_expected_files_are_saved(self, build):
        path = build()
        assert [p.name for p in path.parent.iterdir()] == [path.name]
        assert sorted(p.name for p in path.iterdir()) == [
            "baseline.json",
            "manifest.json",
            "packages.jsonl.gz",
        ]


class TestLoad:
    @pytest.mark.parametrize("name", ["manifest.json", "baseline.json", "packages.jsonl.gz"])
    @pytest.mark.parametrize("data", [None, b"", b"{}", gzip.compress(b"{}\n")])
    def test_missing_or_changed_files_are_detected(self, build, name, data):
        path = build()
        (path / name).unlink()
        if data is not None:
            (path / name).write_bytes(data)
        with pytest.raises(SnapshotError):
            snapshot.load(path)

    def test_truncated_packages_are_detected(self, build):
        path = build()
        file = path / "packages.jsonl.gz"
        file.write_bytes(file.read_bytes()[:-20])
        with pytest.raises(SnapshotError):
            snapshot.load(path)

    def test_unknown_schema(self, build):
        path = build()
        manifest = json.loads((path / "manifest.json").read_text())
        (path / "manifest.json").write_text(json.dumps({**manifest, "schema_version": 99}))
        with pytest.raises(SnapshotError, match="schema"):
            snapshot.load(path)


class TestConsistency:
    """Manifests that contradict themselves or the data, with correct checksums."""

    def rewrite(self, path, change, lines=None):
        manifest = json.loads((path / "manifest.json").read_text())
        change(manifest)
        if lines is not None:
            data = b"".join(line + b"\n" for line in lines)
            (path / "packages.jsonl.gz").write_bytes(gzip.compress(data))
            manifest["packages_sha256"] = hashlib.sha256(data).hexdigest()
        (path / "manifest.json").write_text(json.dumps(manifest))

    def lines(self, path):
        return gzip.decompress((path / "packages.jsonl.gz").read_bytes()).splitlines()

    @pytest.mark.parametrize(
        "problem, change",
        [
            ("status", lambda m: m.update(status="PARTIAL")),
            ("coverage", lambda m: m["coverage"]["all"].update(collected=3)),
            ("coverage", lambda m: m["coverage"]["baseline"].update(ratio=0.5)),
            ("more than once", lambda m: m.update(not_attempted=["alpha"])),
            ("status", lambda m: m.update(not_attempted=["extra"])),
            ("do not match the lists", lambda m: m.update(not_attempted=["extra"])),
            ("do not match the lists", lambda m: m["targets"].update(extra="extra")),
        ],
    )
    def test_manifest(self, build, problem, change):
        path = build()
        self.rewrite(path, change)
        with pytest.raises(SnapshotError, match=problem):
            snapshot.load(path)

    @pytest.mark.parametrize(
        "problem, change",
        [
            ("more than once", lambda lines: lines + lines[-1:]),
            ("not sorted", lambda lines: lines[::-1]),
            ("do not match the lists", lambda lines: lines[1:]),
            ("another package", lambda lines: [lines[0].replace(b'"name":"alpha"}', b'"name":"x"}'), *lines[1:]]),
            ("newer", lambda lines: [re.sub(rb'"fetched_at":"2', b'"fetched_at":"3', x) for x in lines]),
        ],
    )
    def test_packages(self, build, problem, change):
        path = build()
        self.rewrite(path, lambda manifest: None, change(self.lines(path)))
        with pytest.raises(SnapshotError, match=problem):
            snapshot.load(path)

    @pytest.mark.parametrize(
        "problem, change",
        [("duplicates", lambda rows: rows + rows[:1]), ("wrong size", lambda rows: rows[1:])],
    )
    def test_baseline(self, build, problem, change):
        path = build()
        rows = change(json.loads((path / "baseline.json").read_text()))
        data = json.dumps(rows).encode()
        (path / "baseline.json").write_bytes(data)
        self.rewrite(path, lambda m: m.update(baseline_sha256=hashlib.sha256(data).hexdigest()))
        with pytest.raises(SnapshotError, match=problem):
            snapshot.load(path)

    def test_a_bad_snapshot_is_not_saved(self, collect, monkeypatch):
        root = collect()
        monkeypatch.setattr(snapshot, "_coverage", lambda *a, calls=[]: calls.append(1) or len(calls))
        with pytest.raises(SnapshotError, match="coverage"):
            finalize(root)
        assert list((root / "snapshots").iterdir()) == []
        assert fetch.read_run(root / "work")["snapshot_id"] is None


class TestExtraction:
    def test_baseline(self, build, target):
        found = snapshot.extract_baseline(snapshot.load(build()), target)
        assert list(found) == NAMES
        assert found["beta"].requirement_candidate is None

    def test_required(self, build, target):
        requirements = parse_requirements("delta\nbeta>=1.0")
        found = snapshot.extract_required(snapshot.load(build()), target, requirements)
        assert list(found) == ["delta", "beta"]
        assert found["beta"].requirement_candidate == "1.0"

    def test_only_baseline_packages_are_extracted(self, build, target, monkeypatch):
        extracted = []
        real = snapshot.extract
        monkeypatch.setattr(
            snapshot, "extract", lambda name, *a: extracted.append(name) or real(name, *a)
        )
        snapshot.extract_baseline(snapshot.load(build()), target)
        assert sorted(extracted) == NAMES  # "delta" is required but not in the baseline

    def test_packages_that_were_not_collected_have_no_signals(self, build, target):
        loaded = snapshot.load(build(allow_partial=True, beta=http_error(404)))
        baseline = snapshot.extract_baseline(loaded, target)
        required = snapshot.extract_required(loaded, target, parse_requirements("beta\nunknown"))
        assert list(baseline) == NAMES
        for signals, reason in (
            (baseline["beta"], "HTTP 404"),
            (required["beta"], "HTTP 404"),
            (required["unknown"], "not in the snapshot"),
        ):
            assert signals.status.value == "COLLECTION_FAILED"
            assert signals.failure == reason
            assert signals.distribution_status is None


class TestCompact:
    @pytest.mark.parametrize("name", PACKAGES)
    def test_extraction_is_the_same_for_real_packages(self, target, name):
        full, small = PACKAGES[name], compact(PACKAGES[name])
        for specifier in (None, SpecifierSet()):
            assert extract(name, small, target, REFERENCE, specifier) == extract(
                name, full, target, REFERENCE, specifier
            )

    @pytest.mark.parametrize(
        "metadata",
        [
            {},
            {"releases": None},
            {"releases": []},
            {"releases": {"1.0": None}},
            {"releases": {"1.0": ["x"]}},
            {"releases": {"1.0": [{}]}},
            {"info": None, "releases": {}},
            {"info": {}, "releases": {}, "vulnerabilities": None},
            {"info": {"version": None}, "releases": {}, "vulnerabilities": {}},
            {"info": {"version": ""}, "releases": {}, "vulnerabilities": [None, {}, {"id": 5}]},
            package({"1.0": [wheel(requires_python=None)], "2.0": [sdist(requires_python="")]}),
            package({"1.0": [wheel(requires_python="!=3.0*", yanked="no")]}),
        ],
    )
    def test_missing_empty_and_malformed_data_are_kept_as_they_are(self, target, metadata):
        assert compact(metadata) == metadata
        assert extract("x", compact(metadata), target, REFERENCE) == extract(
            "x", metadata, target, REFERENCE
        )

    def test_unwanted_fields_are_left_out(self):
        file = wheel(digests={"sha256": "x"}, size=5)
        data = package({"1.0": [file]}, ownership={"roles": []}, urls=[])
        data["info"].update(author_email="someone@example.test", description="long")
        data["vulnerabilities"] = [{"id": "A", "details": "long"}]
        result = compact(data)
        assert set(result) == {"info", "releases", "vulnerabilities"}
        assert result["info"] == {"version": "1.0"}
        assert "digests" not in result["releases"]["1.0"][0]
        assert result["releases"]["1.0"][0]["size"] == 5
        assert result["vulnerabilities"] == [{"id": "A"}]

    def test_the_input_is_not_changed(self):
        data = package({"1.0": [wheel(digests={})]})
        before = json.dumps(data)
        compact(data)
        assert json.dumps(data) == before

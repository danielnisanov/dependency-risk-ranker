import json
import shutil

import pytest

from conftest import package, sdist, wheel
from dependency_risk import cli, fetch, normalization, processing, snapshot, versions
from dependency_risk.config import parse_target
from dependency_risk.processing import ProcessedError, load_baseline, process_baseline
from dependency_risk.signals import extract
from test_config import VALID
from test_fetch import NAMES, ROOT, http_error
from test_snapshot import build, collect  # noqa: F401 (fixtures)

PACKAGES = {
    "alpha": package({"1.0": [wheel()], "2.0": [wheel(yanked=True)]}),
    "beta": package({"1.0": [sdist()], "2.0": [wheel(date="2025-03-01", requires_python="<3")]}),
    "gamma": package({"1.0": [wheel(requires_python="<3")]}),
}


def answer(name):
    data = PACKAGES[name]
    return json.dumps({**data, "info": {**data["info"], "name": name}}).encode()


@pytest.fixture
def made(build, tmp_path):  # noqa: F811
    """A loaded snapshot and the directory for its processed data."""
    answers = {name: answer(name) for name in PACKAGES}

    def _made(folder="one", **changes):
        path = build(folder, allow_partial=True, **(answers | changes))
        return snapshot.load(path), tmp_path / folder / "processed"

    return _made


def process(made, target):
    return process_baseline(made[0], target, made[1], report=lambda line: None)


def by_name(made, target):
    return {p["name"]: p for p in load_baseline(made[0], target, made[1])}


class TestContent:
    def test_every_baseline_package_by_rank(self, made, target):
        data = made()
        process(data, target)
        packages = load_baseline(data[0], target, data[1])
        assert [(p["rank"], p["name"]) for p in packages] == [(1, "alpha"), (2, "beta"), (3, "gamma")]

    def test_signals_are_those_of_the_extraction(self, made, target):
        data = made()
        process(data, target)
        saved = by_name(data, target)
        for name in NAMES:
            direct = extract(name, PACKAGES[name], target, data[0].reference_time)
            expected = json.loads(json.dumps(processing._record(direct)))
            assert {k: v for k, v in saved[name].items() if k != "rank"} == expected

    def test_all_four_signals_are_saved(self, made, target):
        data = made()
        process(data, target)
        saved = by_name(data, target)
        assert saved["alpha"]["yanked_ratio"] == 0.5
        assert (saved["alpha"]["yanked_releases"], saved["alpha"]["releases_with_distributions"]) == (1, 2)
        assert saved["beta"]["environment_lag_days"] == 59
        assert saved["beta"]["distribution_status"] == "SDIST_ONLY"
        assert saved["gamma"]["distribution_status"] == "NO_CANDIDATE"
        assert saved["gamma"]["environment_lag_days"] is None
        assert saved["alpha"]["project_release_age_days"] > 0

    def test_a_failed_package_stays_without_signals(self, made, target):
        data = made(beta=http_error(404))
        process(data, target)
        failed = by_name(data, target)["beta"]
        assert (failed["rank"], failed["status"], failed["failure"]) == (2, "COLLECTION_FAILED", "HTTP 404")
        for signal in ("environment_lag_days", "distribution_status", "project_release_age_days", "yanked_ratio"):
            assert failed[signal] is None

    def test_nothing_about_requirements_is_saved(self, made, target):
        data = made()
        path = process(data, target)
        assert "requirement" not in path.read_text()
        assert "delta" not in path.read_text()  # required, but not in the baseline

    def test_readable_json(self, made, target):
        text = process(made(), target).read_text()
        assert text.startswith('{\n  "schema_version": 1,\n') and text.endswith("}\n")


class TestReuse:
    @pytest.fixture
    def extractions(self, monkeypatch):
        calls = []
        real = processing.extract_baseline
        monkeypatch.setattr(
            processing, "extract_baseline", lambda *a: calls.append(1) or real(*a)
        )
        return calls

    def test_valid_signals_are_not_computed_again(self, made, target, extractions):
        data = made()
        before = process(data, target).read_bytes()
        assert process(data, target).read_bytes() == before
        assert len(extractions) == 1

    def test_the_same_input_gives_the_same_file(self, made, target, tmp_path):
        data = made()
        first = process(data, target).read_bytes()
        assert process((data[0], tmp_path / "elsewhere"), target).read_bytes() == first

    @pytest.mark.parametrize(
        "damage",
        [
            lambda text: "",
            lambda text: text[:-20],
            lambda text: "[]",
            lambda text: "{}",
            lambda text: text.replace('"schema_version": 1', '"schema_version": 2'),
            lambda text: text.replace('"yanked_ratio": 0.5', '"yanked_ratio": 0.4'),
            lambda text: text.replace('"packages": [', '"packages": [], "x": ['),
        ],
    )
    def test_a_damaged_file_is_rejected_and_replaced(self, made, target, extractions, damage):
        data = made()
        path = process(data, target)
        good = path.read_text()
        path.write_text(damage(good))
        with pytest.raises(ProcessedError):
            load_baseline(data[0], target, data[1])
        process(data, target)
        assert path.read_text() == good
        assert len(extractions) == 2

    def test_not_computed_yet(self, made, target):
        with pytest.raises(ProcessedError, match="not computed"):
            data = made()
            load_baseline(data[0], target, data[1])


class TestProvenance:
    @pytest.mark.parametrize("change", [{"python_version": "3.12.1"}, {"libc_version": "2.17"}])
    def test_another_target(self, made, target, change):
        data = made()
        process(data, target)
        with pytest.raises(ProcessedError, match="target_environment"):
            load_baseline(data[0], parse_target({**VALID, **change}), data[1])

    def test_another_snapshot(self, made, target):
        data, other = made(), made("two", alpha=answer("alpha").replace(b"2025-01-01", b"2024-01-01"))
        process(data, target)
        with pytest.raises(ProcessedError, match="packages_sha256"):
            load_baseline(other[0], target, data[1])

    def test_another_packaging_version(self, made, target, monkeypatch):
        data = made()
        process(data, target)
        monkeypatch.setattr(processing, "version", lambda name: "0")
        with pytest.raises(ProcessedError, match="packaging_version"):
            load_baseline(data[0], target, data[1])

    @pytest.mark.parametrize("module", ["config", "versions", "signals"])
    def test_other_extraction_code(self, made, target, monkeypatch, tmp_path, module):
        data = made()
        process(data, target)
        copy = tmp_path / "changed.py"
        source = processing.Path(getattr(processing, module).__file__).read_text(encoding="utf-8")
        copy.write_text(source + "\n# changed\n", encoding="utf-8")
        monkeypatch.setattr(getattr(processing, module), "__file__", str(copy))
        with pytest.raises(ProcessedError, match="extraction_sha256"):
            load_baseline(data[0], target, data[1])

    def test_line_endings_are_not_a_change(self, monkeypatch, tmp_path):
        before = processing._extraction_checksum()
        source = processing.Path(versions.__file__).read_bytes().replace(b"\r\n", b"\n")
        copy = tmp_path / "versions.py"
        copy.write_bytes(source.replace(b"\n", b"\r\n"))
        monkeypatch.setattr(versions, "__file__", str(copy))
        assert processing._extraction_checksum() == before

    def test_everything_is_recorded(self, made, target):
        data = made()
        recorded = json.loads(process(data, target).read_text())["provenance"]
        assert recorded["snapshot_id"] == data[0].manifest["snapshot_id"]
        assert recorded["coverage"] == data[0].manifest["coverage"]["baseline"]
        assert recorded["target_environment"] == VALID


class TestRunInfo:
    def test_written_when_computed(self, made, target):
        data = made()
        before = processing.utc_now()
        process(data, target)
        info = processing.run_info(data[1])
        assert info["processed_at"] >= before.isoformat()
        assert info["duration_seconds"] >= 0
        assert (info["packages"], info["extracted"]) == (3, 3)
        assert info["snapshot_id"] == data[0].manifest["snapshot_id"]

    def test_not_written_when_up_to_date(self, made, target):
        data = made()
        process(data, target)
        before = (data[1] / processing.RUN_INFO_FILE).read_bytes()
        process(data, target)
        assert (data[1] / processing.RUN_INFO_FILE).read_bytes() == before

    def test_does_not_change_the_signals_file(self, made, target, tmp_path):
        data = made()
        first = process(data, target).read_bytes()
        (data[1] / processing.BASELINE_FILE).unlink()
        assert process(data, target).read_bytes() == first

    @pytest.mark.parametrize(
        "damage",
        [
            lambda d: (d / processing.RUN_INFO_FILE).unlink(),
            lambda d: (d / processing.RUN_INFO_FILE).write_text("{"),
            lambda d: (d / processing.RUN_INFO_FILE).write_text('{"signals_sha256": "x"}'),
            lambda d: (d / processing.BASELINE_FILE).unlink(),
        ],
    )
    def test_unknown_unless_it_matches_the_signals(self, made, target, damage):
        data = made()
        process(data, target)
        damage(data[1])
        assert processing.run_info(data[1]) is None

    def test_a_wrong_run_info_does_not_block_the_signals(self, made, target):
        data = made()
        process(data, target)
        (data[1] / processing.RUN_INFO_FILE).write_text("{")
        assert len(load_baseline(data[0], target, data[1])) == 3


def test_command(made, monkeypatch, tmp_path, capsys):
    data, _ = made()
    monkeypatch.chdir(tmp_path)
    shutil.copytree(data.path, tmp_path / "data" / "prepared" / "snapshot")
    (tmp_path / "config").mkdir()
    shutil.copy(ROOT / "config" / "target.json", tmp_path / "config")
    assert cli.main(["process"]) == 0
    out = capsys.readouterr().out
    assert "3 of 3 baseline packages" in out and out.count("saved data") == 2
    assert cli.main(["process"]) == 0
    out = capsys.readouterr().out
    assert out.count("up to date, nothing was saved") == 2 and "processed 20" in out
    processed = tmp_path / "data" / "prepared" / "processed"
    assert sorted(p.name for p in processed.iterdir()) == sorted(
        [processing.BASELINE_FILE, processing.RUN_INFO_FILE, processing.STATISTICS_FILE]
    )


def test_statistics_do_not_depend_on_requirements(made, monkeypatch, tmp_path):
    data, _ = made()
    files = []
    for folder, requirements in (("a", "beta\n"), ("b", "gamma>=2\nunknown\n")):
        root = tmp_path / folder
        root.mkdir()
        (root / "requirements.txt").write_text(requirements)
        shutil.copytree(data.path, root / "data" / "prepared" / "snapshot")
        shutil.copytree(ROOT / "config", root / "config")
        monkeypatch.chdir(root)
        assert cli.main(["process"]) == 0
        files.append((root / "data" / "prepared" / "processed" / processing.STATISTICS_FILE).read_bytes())
    assert files[0] == files[1]


def run(made, target):
    processing.process(made[0], target, made[1], report=lambda line: None)


class TestStatistics:
    def test_built_from_the_saved_signals(self, made, target):
        data = made(beta=http_error(404))
        run(data, target)
        statistics = processing.load_statistics(data[0], target, data[1])
        packages = load_baseline(data[0], target, data[1])
        assert statistics == normalization.build(packages)
        assert statistics["project_release_age_days"]["valid"] == 2
        assert statistics["project_release_age_days"]["missing"] == 1
        assert statistics["distribution_status"]["counts"] == {
            "COMPATIBLE_WHEEL": 1,
            "SDIST_ONLY": 0,
            "NO_CANDIDATE": 1,
        }

    def test_readable_json_with_values_on_one_line(self, made, target):
        data = made()
        run(data, target)
        text = (data[1] / processing.STATISTICS_FILE).read_text()
        assert '"values": [' in text and text.endswith("}\n")
        assert all(line.count("[") <= 1 for line in text.splitlines())

    def test_up_to_date_statistics_are_kept(self, made, target):
        data = made()
        run(data, target)
        before = (data[1] / processing.STATISTICS_FILE).read_bytes()
        run(data, target)
        assert (data[1] / processing.STATISTICS_FILE).read_bytes() == before

    def test_rebuilding_statistics_does_not_extract_signals(self, made, target, monkeypatch):
        data = made()
        run(data, target)
        good = (data[1] / processing.STATISTICS_FILE).read_bytes()
        (data[1] / processing.STATISTICS_FILE).write_text("{")
        monkeypatch.setattr(processing, "extract_baseline", lambda *a: pytest.fail("extracted"))
        run(data, target)
        assert (data[1] / processing.STATISTICS_FILE).read_bytes() == good

    @pytest.mark.parametrize(
        "damage",
        [
            lambda text: "",
            lambda text: text.replace('"version": 1', '"version": 2'),
            lambda text: text.replace('"NO_CANDIDATE": 1', '"NO_CANDIDATE": 2'),
            lambda text: text.replace('"signals_sha256": "', '"signals_sha256": "0'),
        ],
    )
    def test_statistics_that_do_not_fit_are_rejected(self, made, target, damage):
        data = made()
        run(data, target)
        path = data[1] / processing.STATISTICS_FILE
        path.write_text(damage(path.read_text()))
        with pytest.raises(ProcessedError):
            processing.load_statistics(data[0], target, data[1])

    def test_changed_values_with_a_matching_checksum_are_rejected(self, made, target):
        data = made()
        run(data, target)
        path = data[1] / processing.STATISTICS_FILE
        saved = json.loads(path.read_text())
        saved["signals"]["project_release_age_days"]["values"][0] += 1
        saved["statistics_sha256"] = processing._checksum(saved["signals"])
        path.write_text(json.dumps(saved))
        with pytest.raises(ProcessedError, match="do not match the signals"):
            processing.load_statistics(data[0], target, data[1])

    def test_new_signals_make_old_statistics_invalid(self, made, target):
        data = made()
        run(data, target)
        (data[1] / processing.BASELINE_FILE).unlink()
        processing.process_baseline(data[0], target, data[1], report=lambda line: None)
        assert processing.load_statistics(data[0], target, data[1])  # same signals: still valid
        signals = json.loads((data[1] / processing.BASELINE_FILE).read_text())
        signals["packages"][0]["project_release_age_days"] += 1
        signals["signals_sha256"] = processing._checksum(signals["packages"])
        (data[1] / processing.BASELINE_FILE).write_text(json.dumps(signals))
        with pytest.raises(ProcessedError, match="signals_sha256"):
            processing.load_statistics(data[0], target, data[1])

    def test_no_statistics_without_valid_signals(self, made, target):
        data = made()
        with pytest.raises(ProcessedError, match="not computed"):
            processing.process_statistics(data[0], target, data[1], report=lambda line: None)
        assert not (data[1] / processing.STATISTICS_FILE).exists()


def test_processing_needs_no_network(made, target, monkeypatch):
    data = made()

    def forbidden(*args):
        raise AssertionError("network was used")

    monkeypatch.setattr(fetch, "open_url", forbidden)
    monkeypatch.setattr(fetch, "urlopen", forbidden)
    process(data, target)

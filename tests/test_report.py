import json
import shutil
import socket

import pytest

from dependency_risk import cli, recommendations, report, scoring
from dependency_risk.config import parse_requirements
from test_processing import answer, made  # noqa: F401 (fixtures)
from test_recommendations import prepared  # noqa: F401 (fixture)
from test_snapshot import build, collect  # noqa: F401 (fixtures)

ALL = "alpha\nbeta>=1.0\ngamma\ndelta\n"


@pytest.fixture
def analysis(prepared, target, tmp_path):  # noqa: F811
    def _analysis(text=ALL, count=10):
        active, directory, _ = prepared
        path = tmp_path / "requirements.txt"
        path.write_text(text)
        return report.analyze(active, target, directory, path, parse_requirements(text), count)

    return _analysis


def test_ranking_and_recommendations_are_those_of_the_model(prepared, target, analysis):
    active, directory, _ = prepared
    requirements = parse_requirements(ALL)
    result = analysis()
    assert [{k: v for k, v in a.items() if k != "requirement"} for a in result["ranking"]] == scoring.assess_requirements(
        active, target, directory, requirements
    )
    assert result["recommendations"] == recommendations.recommend_requirements(active, target, directory, requirements)
    assert [a["requirement"] for a in result["ranking"] if a["name"] == "beta"] == [">=1.0"]


def test_markdown_shows_every_package_and_recommendation(analysis):
    result = analysis()
    text = report.markdown(result)
    assert text.startswith("# Which of my dependencies will ruin my weekend?")
    rows = [line for line in text.splitlines() if line.startswith("| ") and not line.startswith("| #")]
    assert len(rows) == len(result["ranking"]) == 4
    for a, row in zip(result["ranking"], rows):
        assert row.startswith(f"| {a['rank']} | `{a['name']}` |") and a["priority"] in row
    for r in result["recommendations"]:
        assert f"`{r['name']}`: {r['recommendation']}" in text and r["explanation"] in text


def test_markdown_and_json_agree(analysis, tmp_path):
    result = analysis()
    paths = report.write(result, tmp_path / "out")
    saved = json.loads(paths[0].read_text(encoding="utf-8"))
    assert saved == json.loads(json.dumps(result))
    text = paths[1].read_text(encoding="utf-8")
    for a in saved["ranking"]:
        assert f"| {a['rank']} | `{a['name']}` |" in text
        if a["risk_score"] is not None:
            assert f"{a['risk_score']:.1f}" in text


def test_missing_values_and_critical_findings(analysis):
    result = analysis("gamma\nunknown\ndelta\n")
    by_name = {a["name"]: a for a in result["ranking"]}
    assert by_name["unknown"]["risk_score"] is None and by_name["unknown"]["score_coverage"] == "UNAVAILABLE"
    assert by_name["gamma"]["raw"]["environment_lag_days"] is None
    assert by_name["delta"]["requirement"] is None
    text = report.markdown(result)
    row = {line.split(" | ")[1]: line for line in text.splitlines() if line.startswith("| ") and "`" in line}
    assert "| n/a | STANDARD |" in row["`unknown`"]
    assert "NO_ENVIRONMENT_CANDIDATE" in row["`gamma`"] and "| CRITICAL |" in row["`gamma`"]
    assert result["summary"]["critical"] == 1
    assert [i["name"] for i in result["summary"]["attention"]] == ["gamma"]
    assert "**Needs immediate attention:**" in text and "#1 `gamma`: NO_ENVIRONMENT_CANDIDATE" in text


def test_count_limits_only_the_recommendations(analysis):
    result = analysis(count=2)
    assert len(result["ranking"]) == 4 and len(result["recommendations"]) == 2
    assert "## Top 2 recommendations" in report.markdown(result)


def test_same_input_same_files(analysis, tmp_path):
    first = report.write(analysis(), tmp_path / "a")
    second = report.write(analysis(), tmp_path / "b")
    assert [p.read_bytes() for p in first] == [p.read_bytes() for p in second]


def test_command_works_offline(prepared, monkeypatch, tmp_path, capsys):  # noqa: F811
    active, directory, raw = prepared
    work = tmp_path / "work"
    shutil.copytree(active.path, work / "data" / "prepared" / "snapshot")
    shutil.copytree(directory, work / "data" / "prepared" / "processed")
    shutil.copytree(cli.Path(__file__).parent.parent / "config", work / "config")
    (work / "mine.txt").write_text("delta\nalpha\n")
    shutil.rmtree(raw)

    def no_network(*args, **kwargs):
        raise AssertionError("network used")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    monkeypatch.chdir(work)
    assert cli.main(["score", "--requirements", "mine.txt"]) == 0
    out = capsys.readouterr().out
    assert "mine.txt: 2 packages assessed" in out and "Report: data/results/report.md" in out
    saved = json.loads((work / "data" / "results" / "report.json").read_text(encoding="utf-8"))
    assert sorted(a["name"] for a in saved["ranking"]) == ["alpha", "delta"]

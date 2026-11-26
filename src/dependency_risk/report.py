"""The report: one analysis, written as JSON, Markdown and a short terminal summary.

Every format reads the same analysis. Nothing here scores, ranks or recommends; numbers are rounded for
display only, and the JSON keeps them as computed. Definitions: RISK_MODEL.md.
"""

import hashlib
import json
from collections.abc import Mapping
from pathlib import Path

from packaging.requirements import Requirement

from . import recommendations, scoring, snapshot
from .config import SUPPORTED, Target
from .fetch import write_atomically

TITLE = "Which of my dependencies will ruin my weekend?"
SCHEMA_VERSION = 1
JSON_FILE, MARKDOWN_FILE = "report.json", "report.md"
SIGNALS = {
    "environment_lag_days": "Lag",
    "project_release_age_days": "Age",
    "distribution_status": "Distribution",
}


def analyze(
    active: snapshot.Snapshot,
    target: Target,
    directory: Path,
    requirements_file: Path,
    requirements: Mapping[str, Requirement],
    count: int = 10,
) -> dict:
    """The complete result that every format is written from."""
    ranking, top = recommendations.analyze(active, target, directory, requirements, count)
    by_name = {r["name"]: r for r in top}
    manifest = active.manifest
    coverage = {c: sum(a["score_coverage"] == c for a in ranking) for c in (scoring.FULL, scoring.PARTIAL, scoring.UNAVAILABLE)}
    return {
        "schema_version": SCHEMA_VERSION,
        "title": TITLE,
        "requirements": {
            "file": requirements_file.as_posix(),
            "sha256": hashlib.sha256(requirements_file.read_bytes()).hexdigest(),
            "packages": len(requirements),
        },
        "target": {**SUPPORTED, "python_version": str(target.python_version), "libc_version": "{}.{}".format(*target.glibc)},
        "snapshot": {
            "snapshot_id": manifest["snapshot_id"],
            "status": manifest["status"],
            "reference_time": manifest["reference_time"],
            "baseline_coverage": manifest["coverage"]["baseline"],
            "failures": manifest["failures"],
        },
        "summary": {
            "assessed": len(ranking),
            "score_coverage": coverage,
            "critical": sum(a["priority"] == scoring.CRITICAL for a in ranking),
            "attention": [
                {
                    "rank": a["rank"],
                    "name": a["name"],
                    "findings": a["findings"],
                    "recommendation": by_name[a["name"]]["recommendation"] if a["name"] in by_name else None,
                }
                for a in ranking
                if a["priority"] == scoring.CRITICAL
            ],
        },
        "ranking": [{**a, "requirement": _requirement(requirements.get(a["name"]))} for a in ranking],
        "recommendations": top,
    }


def write(result: Mapping, directory: Path) -> tuple[Path, Path]:
    """Writes report.json and report.md; the same result always gives the same bytes."""
    directory.mkdir(parents=True, exist_ok=True)
    paths = directory / JSON_FILE, directory / MARKDOWN_FILE
    write_atomically(paths[0], (json.dumps(result, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    write_atomically(paths[1], markdown(result).encode("utf-8"))
    return paths


def markdown(result: Mapping) -> str:
    lines = [f"# {result['title']}", "", "## Overview", ""]
    summary, snap, coverage = result["summary"], result["snapshot"], result["snapshot"]["baseline_coverage"]
    target = result["target"]
    scored = summary["score_coverage"]
    failed = ", ".join(f"`{f['name']}` ({f['reason']})" for f in snap["failures"] if f.get("in_baseline"))
    lines += [
        f"- **Requirements file:** `{result['requirements']['file']}` ({result['requirements']['packages']} packages)",
        f"- **Target environment:** {target['python_implementation']} {target['python_version']}, "
        f"{target['operating_system']} {target['architecture']}, {target['libc']} {target['libc_version']}",
        f"- **Snapshot:** `{snap['snapshot_id']}` ({snap['status']}), reference time {snap['reference_time'][:16].replace('T', ' ')} UTC",
        f"- **Baseline coverage:** {coverage['collected']:,} of {coverage['requested']:,} top PyPI packages "
        f"({coverage['ratio']:.2%})" + (f"; not collected: {failed}" if failed else ""),
        f"- **Assessed:** {summary['assessed']} packages; Risk Score full {scored['FULL']}, "
        f"partial {scored['PARTIAL']}, unavailable {scored['UNAVAILABLE']}",
        f"- **Critical findings:** {summary['critical']} package(s)",
        "",
    ]
    if summary["attention"]:
        lines += ["**Needs immediate attention:**", ""]
        for item in summary["attention"]:
            action = f": {item['recommendation']}" if item["recommendation"] else ""
            lines.append(f"- #{item['rank']} `{item['name']}`: {', '.join(item['findings'])}{action}")
        lines.append("")

    lines += [
        "## Dependency ranking",
        "",
        "Packages with critical findings come first, whatever their score. The Risk Score (0 to 100) compares",
        "Lag, Age and Distribution with the baseline; a critical finding (no usable release, no release the",
        "requirement allows, or a reported vulnerability in the required version) needs action regardless of how",
        "the package compares. Each signal shows its raw value and, in brackets, its normalized score: the share",
        "of baseline packages with a strictly better value (0 to 1). Values are rounded for display.",
        "",
        "| # | Package | Requirement | Risk Score | Priority | Lag (days) | Age (days) | Distribution | Critical findings |",
        "|---:|---|---|---:|---|---|---|---|---|",
    ]
    for a in result["ranking"]:
        cells = [
            str(a["rank"]),
            f"`{a['name']}`",
            f"`{a['requirement']}`" if a["requirement"] else "any",
            _score(a),
            a["priority"],
            *(_signal(a, key) for key in SIGNALS),
            ", ".join(a["findings"]) or "none",
        ]
        lines.append("| " + " | ".join(cells) + " |")
    lines.append("")

    lines += [
        f"## Top {len(result['recommendations'])} recommendations",
        "",
        "Installed versions and how the code uses each package are unknown, so every change needs a check of",
        "imports and behaviour. Nothing is changed automatically.",
        "",
    ]
    for r in result["recommendations"]:
        lines += _recommendation(r)

    lines += [
        "## Methodology and limitations",
        "",
        "- **Relative score.** Each signal is normalized against the same signal of the baseline (the top PyPI",
        "  packages in the snapshot): the share of baseline packages strictly better. The Risk Score is 100 x",
        "  the root mean square of the three normalized signals, with equal weights. No absolute thresholds.",
        "- **Signals.** Environment Lag: days between the latest eligible release and the newest release usable",
        "  on the target. Project Release Age: days from the latest release to the snapshot's reference time.",
        "  Distribution Status: whether the newest usable release has a compatible wheel, only a source",
        "  distribution, or no usable release exists.",
        "- **Score and findings are separate.** Critical findings never change the score; they set the Treatment",
        "  Priority, which orders the ranking first.",
        "- **Limits.** PyPI JSON metadata only. Compatibility is judged from metadata (wheel tags and",
        "  `requires_python`); runtime and API compatibility are not verified. Vulnerability data covers only the",
        "  most recent release; \"none reported\" is not proof of safety, and `UNKNOWN` means the data describes",
        "  another version. Alternatives come only from literal statements in package descriptions.",
        "- **Lag and Distribution are nearly binary** after normalization: one day of lag, or a source-only",
        "  release, already places a package near the top of the baseline. Lag also depends on the target glibc,",
        "  because some newer wheels need a newer glibc.",
        "",
        "Full definitions: `RISK_MODEL.md`.",
        "",
    ]
    return "\n".join(lines)


def terminal(result: Mapping, paths: tuple[Path, Path]) -> str:
    summary, coverage = result["summary"], result["snapshot"]["baseline_coverage"]
    scored = summary["score_coverage"]
    lines = [
        result["title"],
        f"{result['requirements']['file']}: {summary['assessed']} packages assessed "
        f"(score full {scored['FULL']}, partial {scored['PARTIAL']}, unavailable {scored['UNAVAILABLE']})",
        f"Baseline: snapshot {result['snapshot']['snapshot_id']}, {coverage['collected']:,} of "
        f"{coverage['requested']:,} packages ({coverage['ratio']:.2%})",
        f"Critical findings: {summary['critical']} package(s)",
    ]
    for item in summary["attention"]:
        action = f" -> {item['recommendation']}" if item["recommendation"] else ""
        lines.append(f"  #{item['rank']} {item['name']}: {', '.join(item['findings'])}{action}")
    lines.append(f"Top {len(result['recommendations'])}:")
    for r in result["recommendations"]:
        lines.append(f"  {r['rank']:>2}. {r['name']:<20} {_score(r):>12}  {r['recommendation']}")
    lines += [f"Report: {paths[1].as_posix()}", f"JSON:   {paths[0].as_posix()}"]
    return "\n".join(lines)


def _recommendation(r: Mapping) -> list[str]:
    lines = [
        f"### {r['rank']}. `{r['name']}`: {r['recommendation']}",
        "",
        f"Risk Score {_score(r)} · {r['priority']} · action `{r['action']}`",
        "",
        r["explanation"],
        "",
    ]
    if r["findings"]:
        remaining = f"; open after this recommendation: {', '.join(r['remaining_findings'])}" if r["remaining_findings"] else ""
        lines.append(f"- **Critical findings:** {', '.join(r['findings'])}{remaining}")
    ids = "; ".join(", ".join(group) for group in r["vulnerabilities"])
    lines.append(f"- **Vulnerabilities:** {r['vulnerability_status'] or 'UNKNOWN'}" + (f": {ids}" if ids else ""))
    v = r["versions"]
    lines.append(
        f"- **Versions:** requirement `{v['requirement'] or 'any'}`; usable on the target: "
        f"{v['environment_candidate'] or 'none'}; allowed by the requirement: {v['requirement_candidate'] or 'none'}; "
        f"latest: {v['latest_eligible'] or 'none'}"
    )
    for e in r["evidence"]:
        lines.append(f"- **Own statement ({e['kind'].replace('_', ' ')}):** \"{e['text']}\"")
    for a in r["alternatives"]:
        score = f"Risk Score {a['risk_score']:.1f}, {a['priority']}, vulnerabilities {a['vulnerability_status']}" if a.get("risk_score") is not None else "no Risk Score"
        lines.append(f"- **Alternative `{a['name']}`:** {a['status']}: {a['reason']} ({score})")
        for e in a["evidence"]:
            lines.append(f"  - {e['type']} (`{e['source']}`): \"{e['text']}\"")
    lines.append("")
    return lines


def _score(a: Mapping) -> str:
    if a["risk_score"] is None:
        return "n/a"
    return f"{a['risk_score']:.1f}" + (" (partial)" if a["score_coverage"] == scoring.PARTIAL else "")


def _signal(a: Mapping, key: str) -> str:
    raw = a["raw"].get(key) if "raw" in a else a["drivers"][key]["raw"]
    normalized = a["normalized"].get(key) if "normalized" in a else a["drivers"][key]["normalized"]
    if raw is None:
        return "n/a"
    return f"{raw} ({normalized:.2f})" if normalized is not None else f"{raw} (n/a)"


def _requirement(requirement: Requirement | None) -> str | None:
    return str(requirement.specifier) if requirement is not None and requirement.specifier else None

#!/usr/bin/env python3
"""Deterministic modular ranking over the frozen scan dossier.

Ranking modules are small independent adapters. Each takes the frozen scan
dossier plus its launch configuration and returns one score and evidence
citation per item. The launch `ranking` parameter selects modules and weights
as comma-separated `module=weight` pairs; an empty string disables ranking.
Module identity, version, and weight, and every per-item score and evidence
citation, are recorded in RANKING.json and the final REPORT.md so a ranked
result is explainable and reproducible. Agents never fetch ranking evidence;
only the scanner collects it. Adding a module means registering it here, then
enabling it per launch through the `ranking` parameter — no graph change.

"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from triage_common import json_dump, markdown_cell, params


def rank_by_maintainer(scan: dict[str, Any], config: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Score items by the author's commit count among collected contributors."""
    contributors = scan.get("contributors") if isinstance(scan.get("contributors"), list) else []
    source = f"GET /repos/{scan.get('repository', '')}/contributors"
    top = contributors[0]["contributions"] if contributors else 0
    scores: dict[str, dict[str, Any]] = {}
    for candidate in scan.get("candidates", []):
        if not isinstance(candidate, dict) or not isinstance(candidate.get("key"), str):
            raise ValueError("scan candidate lacks a key")
        key = candidate["key"]
        author = candidate.get("author")
        author = author if isinstance(author, str) else ""
        standing = next((entry for entry in contributors if entry.get("login") == author), None) if author else None
        if standing is None:
            detail = f"author={author or '(none)'} not among {len(contributors)} collected contributors" if contributors else "contributor standings were not collected"
            scores[key] = {"score": 0.0, "evidence": f"{detail}; source={source}"}
            continue
        position = contributors.index(standing) + 1
        score = round(standing["contributions"] / top, 4) if top > 0 else 0.0
        scores[key] = {"score": score, "evidence": f"author={author}; contributions={standing['contributions']}; standing={position} of {len(contributors)} collected; source={source}"}
    return scores


# The module registry. Adding a module is one function plus one entry here;
# launches then enable, weight, or remove it through the `ranking` parameter.
MODULES: dict[str, dict[str, Any]] = {
    "rank-by-maintainer": {
        "name": "rank-by-maintainer",
        "version": 1,
        "description": "Ranks items by the author's contribution standing (commit count) in the repository.",
        "default_weight": 1.0,
        "score": rank_by_maintainer,
    },
}


def parse_ranking(spec: Any) -> list[dict[str, Any]]:
    """Parse the launch `ranking` parameter into validated module configurations."""
    if spec is None:
        spec = ""
    if not isinstance(spec, str):
        raise ValueError("ranking must be a string of comma-separated module[=weight] pairs")
    modules: list[dict[str, Any]] = []
    seen: set[str] = set()
    for token in spec.split(","):
        token = token.strip()
        if not token:
            continue
        name, separator, weight_text = token.partition("=")
        name = name.strip()
        if name not in MODULES:
            raise ValueError(f"unknown ranking module: {name!r}; known modules: {', '.join(sorted(MODULES))}")
        if name in seen:
            raise ValueError(f"duplicate ranking module: {name}")
        seen.add(name)
        weight = MODULES[name]["default_weight"]
        if separator:
            try:
                weight = float(weight_text)
            except ValueError:
                raise ValueError(f"ranking module {name} has a non-numeric weight: {weight_text!r}") from None
            if not math.isfinite(weight) or weight <= 0:
                raise ValueError(f"ranking module {name} needs a positive finite weight")
        modules.append({"name": name, "version": MODULES[name]["version"], "weight": weight})
    return modules


def main() -> None:
    scan = json.loads(Path("inputs/scan/CANDIDATES.json").read_text())
    roundup = json.loads(Path("inputs/roundup/ROUNDUP.json").read_text())
    rows, omitted = roundup.get("rows"), roundup.get("omitted")
    if not isinstance(rows, list) or not isinstance(omitted, list):
        raise ValueError("roundup summary is malformed")
    modules = parse_ranking(params().get("ranking", ""))
    module_scores = {module["name"]: MODULES[module["name"]]["score"](scan, module) for module in modules}
    items: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("key"), str):
            raise ValueError("roundup row lacks a key")
        key = row["key"]
        scores: dict[str, dict[str, Any]] = {}
        composite = 0.0
        for module in modules:
            result = module_scores[module["name"]].get(key)
            if not isinstance(result, dict):
                raise ValueError(f"ranking module {module['name']} did not score {key}")
            scores[module["name"]] = result
            composite += module["weight"] * result["score"]
        items.append({"key": key, "composite": round(composite, 4), "scores": scores})
    if modules:
        items.sort(key=lambda item: (-item["composite"], item["key"]))
    json_dump("RANKING.json", {"repository": scan.get("repository"), "kind": scan.get("kind"), "label": scan.get("label"), "modules": modules, "order": [item["key"] for item in items], "items": items, "omitted": omitted})

    lines = ["# SIG CI upstream triage report", "", f"Repository: `{markdown_cell(scan.get('repository', ''))}`  ", f"Kind: `{markdown_cell(scan.get('kind', ''))}`; label: `{markdown_cell(scan.get('label', '') or '(none)')}`", ""]
    rows_by_key = {row["key"]: row for row in rows}
    if modules:
        lines += ["| rank | item | title | classification | priority | confidence | recommendation | score |", "| --- | --- | --- | --- | --- | --- | --- | --- |"]
        for position, item in enumerate(items, start=1):
            row = rows_by_key[item["key"]]
            escaped = {name: markdown_cell(value) for name, value in row.items()}
            lines.append("| {rank} | [{key}]({url}) | {title} | {classification} | {priority} | {confidence} | {recommendation} | {score:.4f} |".format(rank=position, score=item["composite"], **escaped))
        lines += ["", "## Ranking modules", ""]
        for module in modules:
            lines.append(f"- `{module['name']}` v{module['version']}, weight `{module['weight']}` — {MODULES[module['name']]['description']}")
        for module in modules:
            lines += ["", f"### `{module['name']}` evidence", "", "| item | score | evidence |", "| --- | --- | --- |"]
            for item in items:
                result = item["scores"][module["name"]]
                lines.append(f"| `{item['key']}` | {result['score']:.4f} | {markdown_cell(result['evidence'])} |")
    else:
        lines += ["No ranking modules were configured; items appear in scan order.", "", "| item | title | classification | priority | confidence | recommendation |", "| --- | --- | --- | --- | --- | --- |"]
        for row in rows:
            escaped = {name: markdown_cell(value) for name, value in row.items()}
            lines.append("| [{key}]({url}) | {title} | {classification} | {priority} | {confidence} | {recommendation} |".format(**escaped))
    lines += ["", "## Omitted or failed items", ""]
    lines += [f"- `{key}`" for key in omitted] or ["- none"]
    details: list[str] = []
    for item in items:
        detail = Path("inputs") / f"triage[{item['key']}]" / "TRIAGE.md"
        if not detail.exists():
            raise ValueError(f"missing triage detail for {item['key']}")
        details += ["---", "", detail.read_text().strip(), ""]
    lines += [""] + details
    Path("REPORT.md").write_text("\n".join(lines).rstrip() + "\n")
    print(json.dumps({"ranked": len(items), "modules": len(modules), "reported": len(rows), "omitted": len(omitted)}))


if __name__ == "__main__":
    main()

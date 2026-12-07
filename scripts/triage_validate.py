#!/usr/bin/env python3
"""Validate that the final report is an exact, safe projection of captured evidence."""

from __future__ import annotations

import json
from pathlib import Path

from triage_common import CLASSIFICATIONS, CONFIDENCES, PRIORITIES


def main() -> None:
    candidates = json.loads(Path("inputs/scan/CANDIDATES.json").read_text()).get("candidates", [])
    roundup = json.loads(Path("inputs/roundup/ROUNDUP.json").read_text())
    ranking = json.loads(Path("inputs/rank/RANKING.json").read_text())
    report = Path("inputs/rank/REPORT.md").read_text()
    keys = [entry.get("key") for entry in candidates if isinstance(entry, dict)]
    if len(keys) != len(candidates) or len(keys) != len(set(keys)):
        raise ValueError("candidate keys must be present and unique")
    rows, omitted = roundup.get("rows", []), roundup.get("omitted", [])
    row_keys = [row.get("key") for row in rows if isinstance(row, dict)]
    if len(row_keys) != len(rows) or len(row_keys) != len(set(row_keys)):
        raise ValueError("report has duplicate or malformed rows")
    if set(row_keys) | set(omitted) != set(keys) or set(row_keys) & set(omitted):
        raise ValueError("report does not account for every scanned item exactly once")
    for row in rows:
        if row.get("classification") not in CLASSIFICATIONS or row.get("priority") not in PRIORITIES or row.get("confidence") not in CONFIDENCES:
            raise ValueError("triage output uses an invalid enum")
        if not isinstance(row.get("recommendation"), str) or not row["recommendation"].strip():
            raise ValueError("triage recommendation is missing")
        if not isinstance(row.get("url"), str) or not row["url"].startswith("https://github.com/"):
            raise ValueError("report has an invalid item URL")
        if row["key"] not in report:
            raise ValueError("captured report omits a reported key")

    modules, items, order = ranking.get("modules"), ranking.get("items"), ranking.get("order")
    if not isinstance(modules, list) or not isinstance(items, list) or not isinstance(order, list):
        raise ValueError("ranking summary is malformed")
    if ranking.get("omitted") != omitted:
        raise ValueError("ranking does not carry the roundup omissions unchanged")
    for module in modules:
        if not isinstance(module, dict) or not isinstance(module.get("name"), str) or not module["name"]:
            raise ValueError("ranking module lacks a name")
        version, weight = module.get("version"), module.get("weight")
        if isinstance(version, bool) or not isinstance(version, int) or version < 1:
            raise ValueError("ranking module lacks a positive integer version")
        if isinstance(weight, bool) or not isinstance(weight, (int, float)) or not weight > 0:
            raise ValueError("ranking module needs a positive weight")
        if module["name"] not in report:
            raise ValueError("captured report omits a ranking module identity")
    item_keys = [item.get("key") for item in items if isinstance(item, dict)]
    if len(item_keys) != len(items) or len(item_keys) != len(set(item_keys)) or set(item_keys) != set(row_keys):
        raise ValueError("ranking does not cover every reported item exactly once")
    for module in modules:
        name = module["name"]
        for item in items:
            result = item.get("scores", {}).get(name) if isinstance(item.get("scores"), dict) else None
            if not isinstance(result, dict):
                raise ValueError(f"ranking module {name} did not score {item.get('key')}")
            score, evidence = result.get("score"), result.get("evidence")
            if isinstance(score, bool) or not isinstance(score, (int, float)) or not 0.0 <= score <= 1.0:
                raise ValueError(f"ranking module {name} produced an out-of-range score for {item.get('key')}")
            if not isinstance(evidence, str) or not evidence.strip():
                raise ValueError(f"ranking module {name} produced no evidence citation for {item.get('key')}")
    if modules:
        for item in items:
            expected = round(sum(module["weight"] * item["scores"][module["name"]]["score"] for module in modules), 4)
            if item.get("composite") != expected:
                raise ValueError(f"composite score for {item.get('key')} does not match its module scores and weights")
        ranked_keys = [item["key"] for item in sorted(items, key=lambda entry: (-entry["composite"], entry["key"]))]
        if item_keys != ranked_keys or order != ranked_keys:
            raise ValueError("ranked items are not ordered by descending composite score")
    elif order != item_keys:
        raise ValueError("ranking order does not match its items")
    Path("REPORT.md").write_bytes(Path("inputs/rank/REPORT.md").read_bytes())
    print(json.dumps({"validated": True, "candidates": len(keys), "reported": len(rows), "omitted": len(omitted), "modules": len(modules)}))


if __name__ == "__main__":
    main()

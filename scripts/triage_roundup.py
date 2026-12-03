#!/usr/bin/env python3
"""Assemble a deterministic report from captured scan and triage artifacts."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from triage_common import inputs, json_dump, markdown_cell


def mapped_outputs(value: object) -> dict[str, dict[str, Any]]:
    """Find mapped task outputs across controller envelope variants."""
    found: dict[str, dict[str, Any]] = {}

    def visit(node: object, key: str | None = None) -> None:
        if not isinstance(node, dict):
            return
        if key and all(isinstance(node.get(field), str) for field in ("classification", "priority", "confidence", "recommendation")):
            found[key] = node
        for child_key, child in node.items():
            mapped_key = child_key if isinstance(child_key, str) and (child_key.startswith("issue-") or child_key.startswith("pr-")) else key
            visit(child, mapped_key)

    visit(value)
    return found


def main() -> None:
    scan = json.loads(Path("inputs/scan/CANDIDATES.json").read_text())
    candidates = scan.get("candidates", [])
    if not isinstance(candidates, list):
        raise ValueError("scan dossier is malformed")
    triage = mapped_outputs(inputs().get("triage"))
    rows: list[dict[str, Any]] = []
    omitted: list[str] = []
    details: list[str] = []
    for candidate in candidates:
        if not isinstance(candidate, dict) or not isinstance(candidate.get("key"), str):
            raise ValueError("candidate lacks a key")
        key = candidate["key"]
        output = triage.get(key)
        detail = Path("inputs") / f"triage[{key}]" / "TRIAGE.md"
        if output is None or not detail.exists():
            omitted.append(key)
            continue
        row = {"key": key, "url": candidate.get("url", ""), "title": candidate.get("title", ""), "classification": output.get("classification", ""), "priority": output.get("priority", ""), "confidence": output.get("confidence", ""), "recommendation": output.get("recommendation", "")}
        rows.append(row)
        details += ["---", "", detail.read_text().strip(), ""]
    summary = {"repository": scan.get("repository"), "kind": scan.get("kind"), "label": scan.get("label"), "candidates": [candidate.get("key") for candidate in candidates], "rows": rows, "omitted": omitted}
    json_dump("ROUNDUP.json", summary)
    lines = ["# SIG CI upstream triage report", "", f"Repository: `{markdown_cell(scan.get('repository', ''))}`  ", f"Kind: `{markdown_cell(scan.get('kind', ''))}`; label: `{markdown_cell(scan.get('label', '') or '(none)')}`", "", "| item | title | classification | priority | confidence | recommendation |", "| --- | --- | --- | --- | --- | --- |"]
    for row in rows:
        escaped = {name: markdown_cell(value) for name, value in row.items()}
        lines.append("| [{key}]({url}) | {title} | {classification} | {priority} | {confidence} | {recommendation} |".format(**escaped))
    lines += ["", "## Omitted or failed items", ""]
    lines += [f"- `{key}`" for key in omitted] or ["- none"]
    lines += [""] + details
    Path("REPORT.md").write_text("\n".join(lines).rstrip() + "\n")
    print(json.dumps({"reported": len(rows), "omitted": len(omitted)}))


if __name__ == "__main__":
    main()

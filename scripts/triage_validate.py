#!/usr/bin/env python3
"""Validate that the final report is an exact, safe projection of captured evidence."""

from __future__ import annotations

import json
from pathlib import Path

from triage_common import CLASSIFICATIONS, CONFIDENCES, PRIORITIES


def main() -> None:
    candidates = json.loads(Path("inputs/scan/CANDIDATES.json").read_text()).get("candidates", [])
    roundup = json.loads(Path("inputs/roundup/ROUNDUP.json").read_text())
    report = Path("inputs/roundup/REPORT.md").read_text()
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
    print(json.dumps({"validated": True, "candidates": len(keys), "reported": len(rows), "omitted": len(omitted)}))


if __name__ == "__main__":
    main()

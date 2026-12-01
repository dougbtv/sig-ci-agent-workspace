#!/usr/bin/env python3
"""Validate REPORT.md against a fresh read-only repository inspection."""

import json
import os
from pathlib import Path

from repo_inventory import inspect, render_report


root = Path(__file__).resolve().parent.parent
inventory = root / "repositories.tsv"
repos_dir = Path(os.environ.get("SIG_CI_REPOS_DIR", root / "repos"))
records = inspect(inventory, repos_dir)
report = Path("REPORT.md")
expected = render_report(records)
if not report.exists():
    raise SystemExit("REPORT.md is missing")
if report.read_text(encoding="utf-8") != expected:
    raise SystemExit("REPORT.md does not match the attached repository inventory")
print(json.dumps({"repositories": len(records), "validated": True}, sort_keys=True))

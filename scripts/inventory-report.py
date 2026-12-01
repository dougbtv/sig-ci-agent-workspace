#!/usr/bin/env python3
"""Generate REPORT.md and emit the Crucible task result."""

import json
import os
from pathlib import Path

from repo_inventory import inspect, render_report, summary


root = Path(__file__).resolve().parent.parent
inventory = root / "repositories.tsv"
repos_dir = Path(os.environ.get("SIG_CI_REPOS_DIR", root / "repos"))
records = inspect(inventory, repos_dir)
Path("REPORT.md").write_text(render_report(records), encoding="utf-8")
print(json.dumps(summary(records), sort_keys=True))

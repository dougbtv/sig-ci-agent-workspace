"""Small, deterministic helpers for the public GitHub triage workflow."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

CLASSIFICATIONS = {"actionable-bug", "ci-infrastructure", "flaky-test", "needs-information", "duplicate-or-superseded", "ready-or-no-action", "out-of-scope"}
PRIORITIES = {"critical", "high", "medium", "low"}
CONFIDENCES = {"high", "medium", "low"}


def inputs() -> dict[str, Any]:
    path = os.environ.get("CRUCIBLE_INPUTS_FILE")
    value = json.loads(Path(path).read_text()) if path else json.loads(os.environ.get("CRUCIBLE_INPUTS", "{}"))
    if not isinstance(value, dict):
        raise ValueError("Crucible inputs must be a JSON object")
    return value


def params() -> dict[str, Any]:
    value = inputs().get("params", {})
    if not isinstance(value, dict):
        raise ValueError("params must be an object")
    return value


def markdown_cell(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\r", " ").replace("\n", " ").strip()


def json_dump(path: str | Path, value: object) -> None:
    Path(path).write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")

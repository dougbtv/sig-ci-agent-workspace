#!/usr/bin/env python3
"""Read-only inventory and deterministic report support."""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path


def run_git(checkout: Path, *args: str) -> tuple[int, str]:
    completed = subprocess.run(
        ["git", "-C", str(checkout), *args],
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    return completed.returncode, completed.stdout.strip()


def read_inventory(path: Path) -> list[tuple[str, str]]:
    rows: list[tuple[str, str]] = []
    names: set[str] = set()
    for line_number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not raw or raw.startswith("#"):
            continue
        fields = raw.split("\t")
        if len(fields) != 2 or not all(fields):
            raise ValueError(f"{path}:{line_number}: expected name<TAB>url")
        name, url = fields
        if name in names:
            raise ValueError(f"{path}:{line_number}: duplicate name: {name}")
        if "/" in name or name in {".", ".."}:
            raise ValueError(f"{path}:{line_number}: unsafe checkout name: {name}")
        names.add(name)
        rows.append((name, url))
    if not rows:
        raise ValueError(f"{path}: inventory is empty")
    return rows


def inspect(inventory: Path, repos_dir: Path) -> list[dict[str, object]]:
    records: list[dict[str, object]] = []
    for name, expected_url in read_inventory(inventory):
        checkout = repos_dir / name
        record: dict[str, object] = {
            "name": name,
            "url": expected_url,
            "state": "missing",
            "branch": "-",
            "head": "-",
            "dirty": False,
            "ahead": 0,
            "behind": 0,
        }
        if not checkout.exists():
            records.append(record)
            continue
        ok, _ = run_git(checkout, "rev-parse", "--git-dir")
        if ok != 0:
            record["state"] = "invalid"
            records.append(record)
            continue

        record["state"] = "present"
        _, branch = run_git(checkout, "symbolic-ref", "--quiet", "--short", "HEAD")
        _, head = run_git(checkout, "rev-parse", "--short=12", "HEAD")
        _, porcelain = run_git(checkout, "status", "--porcelain")
        record["branch"] = branch or "DETACHED"
        record["head"] = head or "-"
        record["dirty"] = bool(porcelain)

        upstream_ok, upstream = run_git(
            checkout, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}"
        )
        if upstream_ok == 0 and upstream:
            counts_ok, counts = run_git(
                checkout, "rev-list", "--left-right", "--count", f"HEAD...{upstream}"
            )
            if counts_ok == 0:
                ahead, behind = counts.split()
                record["ahead"] = int(ahead)
                record["behind"] = int(behind)
        records.append(record)
    return records


def render_report(records: list[dict[str, object]]) -> str:
    lines = [
        "# SIG CI repository inventory",
        "",
        "| Repository | State | Branch | HEAD | Dirty | Ahead | Behind |",
        "| --- | --- | --- | --- | ---: | ---: | ---: |",
    ]
    for record in records:
        display = {**record, "dirty": "yes" if record["dirty"] else "no"}
        lines.append(
            "| {name} | {state} | {branch} | {head} | {dirty} | {ahead} | {behind} |".format(
                **display
            )
        )
    return "\n".join(lines) + "\n"


def summary(records: list[dict[str, object]]) -> dict[str, int]:
    return {
        "repositories": len(records),
        "present": sum(record["state"] == "present" for record in records),
        "missing": sum(record["state"] == "missing" for record in records),
        "invalid": sum(record["state"] == "invalid" for record in records),
    }


def render_table(records: list[dict[str, object]]) -> str:
    lines = ["NAME\tSTATE\tBRANCH\tHEAD\tDIRTY\tAHEAD\tBEHIND"]
    for record in records:
        lines.append(
            "{name}\t{state}\t{branch}\t{head}\t{dirty}\t{ahead}\t{behind}".format(**record)
        )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--inventory", type=Path, required=True)
    parser.add_argument("--repos-dir", type=Path, required=True)
    parser.add_argument("--format", choices=("json", "table", "report"), default="json")
    args = parser.parse_args()
    records = inspect(args.inventory, args.repos_dir)
    if args.format == "table":
        print(render_table(records))
    elif args.format == "report":
        print(render_report(records), end="")
    else:
        print(json.dumps({"records": records, **summary(records)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

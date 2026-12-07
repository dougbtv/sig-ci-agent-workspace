params = {
    "repo": {"type": "string", "required": True, "doc": "Allowlisted GitHub repository in owner/name form", "pattern": "^[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9._-]+$"},
    "kind": {"type": "string", "default": "issues", "choices": ["issues", "pull_requests"], "doc": "Public artifact kind to collect"},
    "limit": {"type": "int", "default": 4, "min": 1, "max": 8, "doc": "Maximum number of items, bounded at eight"},
    "label": {"type": "string", "default": "", "doc": "Optional issue label; ignored for pull requests"},
    "ranking": {"type": "string", "default": "rank-by-maintainer=1.0", "doc": "Ranking modules over the frozen scan dossier: comma-separated module=weight pairs (weight optional and positive); empty string disables ranking"},
}

# Commands read launch parameters only through CRUCIBLE_INPUTS_FILE.
scan = command(
    name = "scan",
    run = "python3 scripts/triage_scan.py",
    emits = {"items": "list", "repository": "string", "kind": "string", "count": "integer"},
    emits_files = ["CANDIDATES.json", "SCAN.md"],
)

# Each isolated agent gets the captured scan dossier staged read-only. It has no
# declared egress binaries or credentials and produces advisory output only.
triage = skill(
    name = "triage",
    skill = "skills/triage-item",
    over = each(scan.items, max = 8),
    isolated = True,
    required = False,
    emits = {
        # Enum enforcement is deterministic in validate; task output itself is
        # typed as strings so the controller never treats enum labels as fields.
        "classification": "string",
        "priority": "string",
        "confidence": "string",
        "recommendation": "string",
    },
    emits_files = ["TRIAGE.md"],
)

roundup = command(
    name = "roundup",
    run = "python3 scripts/triage_roundup.py",
    depends_on = [scan, triage],
    join = "settled",
    emits = {"reported": "integer", "omitted": "integer"},
    emits_files = ["REPORT.md", "ROUNDUP.json"],
)

# Ranking is a deterministic stage over the frozen dossier. Modules are
# selected and weighted per launch through the `ranking` parameter, so adding,
# tuning, or removing one needs no graph change. Agents never fetch ranking
# evidence; the scanner collected it into the dossier.
rank = command(
    name = "rank",
    run = "python3 scripts/triage_rank.py",
    depends_on = [roundup],
    emits = {"ranked": "integer", "modules": "integer", "reported": "integer", "omitted": "integer"},
    emits_files = ["REPORT.md", "RANKING.json"],
)

validate = command(
    name = "validate",
    run = "python3 scripts/triage_validate.py",
    depends_on = [rank],
    emits = {"validated": "boolean", "candidates": "integer", "reported": "integer", "omitted": "integer", "modules": "integer"},
    emits_files = ["REPORT.md"],
)

workflow(type = "playbook", tasks = [scan, triage, roundup, rank, validate], result = validate)

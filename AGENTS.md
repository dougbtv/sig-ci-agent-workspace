# Agent guidance

This repository is a small, public control plane for read-only SIG CI work.

## Operating rules

- Treat each directory under `repos/` as an independent Git repository.
- Read `repositories.tsv` instead of hard-coding attached repositories.
- Do not reset, clean, force-update, or push an attached repository.
- Keep credentials, model selection, and agent-harness configuration outside this repository.
- Prefer deterministic scripts for collection, validation, and report generation.
- Ranking modules are registered in `scripts/triage_rank.py` and selected per
  launch through the `ranking` parameter; a module scores only over frozen
  scan-dossier evidence and cites that evidence. Do not add network fetches to
  the rank stage — collect ranking evidence in the scanner.
- The dispatched upstream-triage path uses bounded GitHub API collection. Its
  short-lived public-reader token may be projected only as broker-only
  `GITHUB_PUBLIC_READER_TOKEN` for deterministic workflow commands. Do not
  expose the token to an agent, persist it, add a checkout, or add an external
  write path without revisiting its capability boundary and tests.
- Keep generated reports and Crucible run state out of version control.
- Before committing, run `./tests/check.sh` and the Crucible checks documented in `README.md` when a local Crucible binary is available.

## Layout

- `repositories.tsv`: version-controlled repository inventory.
- `repos/`: ignored independent checkouts managed by `bin/bootstrap`.
- `bin/`: operator-facing bootstrap and status commands.
- `scripts/`: deterministic Crucible workflow commands.
- `tests/`: local fixture-based checks that do not contact or mutate remote repositories.

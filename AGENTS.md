# Agent guidance

This repository is a small, public control plane for read-only SIG CI work.

## Operating rules

- Treat each directory under `repos/` as an independent Git repository.
- Read `repositories.tsv` instead of hard-coding attached repositories.
- Do not reset, clean, force-update, or push an attached repository.
- Keep credentials, model selection, and agent-harness configuration outside this repository.
- Prefer deterministic scripts for collection, validation, and report generation.
- The dispatched upstream-triage path uses bounded GitHub API collection. When
  public access is refused, the managed `agentops-github-app` bundle may be
  projected only as broker-only `AGENTOPS_GITHUB_APP` for deterministic workflow
  commands; the scanner mints a short-lived, repository-narrowed reader token
  in memory. Do not expose the bundle, PEM, JWT, or token to an agent, persist
  it, add a checkout, or add an external write path without revisiting its
  capability boundary and tests.
- Keep generated reports and Crucible run state out of version control.
- Before committing, run `./tests/check.sh` and the Crucible checks documented in `README.md` when a local Crucible binary is available.

## Layout

- `repositories.tsv`: version-controlled repository inventory.
- `repos/`: ignored independent checkouts managed by `bin/bootstrap`.
- `bin/`: operator-facing bootstrap and status commands.
- `scripts/`: deterministic Crucible workflow commands.
- `tests/`: local fixture-based checks that do not contact or mutate remote repositories.

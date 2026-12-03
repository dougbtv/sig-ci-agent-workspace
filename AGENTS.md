# Agent guidance

This repository is a small, public control plane for read-only SIG CI work.

## Operating rules

- Treat each directory under `repos/` as an independent Git repository.
- Read `repositories.tsv` instead of hard-coding attached repositories.
- Do not reset, clean, force-update, or push an attached repository.
- Keep credentials, model selection, and agent-harness configuration outside this repository.
- Prefer deterministic scripts for collection, validation, and report generation.
- The dispatched upstream-triage path uses bounded unauthenticated public GitHub
  API collection, or a broker-mediated short-lived GitHub installation token
  when public access is refused. Do not add a token visible to a command or
  agent, a checkout, or an external write path without revisiting its capability
  boundary and tests.
- Keep generated reports and Crucible run state out of version control.
- Before committing, run `./tests/check.sh` and the Crucible checks documented in `README.md` when a local Crucible binary is available.

## Layout

- `repositories.tsv`: version-controlled repository inventory.
- `repos/`: ignored independent checkouts managed by `bin/bootstrap`.
- `bin/`: operator-facing bootstrap and status commands.
- `scripts/`: deterministic Crucible workflow commands.
- `tests/`: local fixture-based checks that do not contact or mutate remote repositories.

# Proposal: Collaborative agentic workflows for vLLM CI

- **Status:** Draft — open for review
- **Author:** Doug Smith ([@dougbtv](https://github.com/dougbtv))

## Proposal

The vLLM CI SIG has asked for agentic help with three things: reviewing pull
requests, ranking the issue/PR backlog so the community fixes the right
things first, and correlating CI failures with community reports.

We propose a solution with two parts:

1. **An agent harness to use —
   [Crucible](https://github.com/neuralmagic/crucible).**
2. **An introductory playbook — issue triage**: the read-only
   `sig-ci-upstream-triage` workflow in this repository.

Together, these are a foundation to build other agentic processes, in this
repository.

## Crucible in brief

[Crucible](https://github.com/neuralmagic/crucible) is a way to run agent
jobs. A **playbook** declares a versioned
workflow graph — deterministic command stages wrapped around isolated
model-judgment stages — and a controller dispatches it to controlled compute
with broker-managed credentials. Runs are bounded (cost, time, network
egress), reviewable, and reproducible. Agents reason over frozen evidence;
they never hold live credentials.

The controller is currently operated by Red Hat. The playbook format and
workflows live in this public repository, are reviewable here, and are
designed to be portable.

## The playbook we have

This repository contains `sig-ci-upstream-triage`, a read-only triage
workflow for upstream issues and PRs:

```text
scan -> triage[item] -> roundup -> rank -> validate
```

A deterministic scanner ([`scripts/triage_scan.py`](../../scripts/triage_scan.py))
collects bounded public GitHub evidence — no repository clone — into a frozen
dossier. Each item gets an isolated triage turn (the
[`triage-item`](../../skills/triage-item/) skill, per
[`crucible.toml`](../../crucible.toml) and
[`workflow.star`](../../workflow.star)) that classifies it and cites evidence.
Deterministic stages assemble, rank
([`scripts/triage_rank.py`](../../scripts/triage_rank.py)), and validate
([`scripts/triage_validate.py`](../../scripts/triage_validate.py)) the report.
The workflow performs no external writes — nothing is posted, labeled,
closed, or merged.

## Proposed home

We propose moving this repository — currently
`dougbtv/sig-ci-agent-workspace` — to
`vllm-project/sig-ci-agent-workspace`, so this foundation lives under the
project's governance and the SIG can build on it directly. A GitHub
repository transfer preserves history, branches, and open pull requests,
and existing links redirect to the new location.

## Modular ranking

Prioritization is a set of small, independent ranking modules over the
frozen dossier, not a hardcoded score. Each module implements a common
adapter contract — per-item score, evidence citation, weight — and is
selected and weighted per launch via configuration, so modules can be added,
tuned, or removed without workflow changes. Reports record module identity,
version, weights, and per-item evidence, so any ranking is explainable and
reproducible.

The first module, **rank-by-maintainer**, scores items by the author's
contribution standing in the repository — commit count among the top
contributors, frozen into the dossier by the scanner. Items from
long-standing maintainers are likely high-signal, and the report says why
each item ranked where it did.

Planned modules: correlating CI failure signatures with issue reports (rank
up issues that match a failing CI signature), model-popularity weighting,
and accelerator weighting.

## Design principles

- **Model-agnostic.** The harness adapts to whatever model and credentials
  an operator brings; the workflow contract has no vendor lock-in.
- **Read-only first.** Collection is GET-only; judgment happens over frozen
  evidence; v1 performs no external writes. Earn trust before touching
  anything.
- **Deterministic where possible.** Collection, ranking, aggregation, and
  validation are command stages; only judgment is delegated to models, in
  isolated turns.
- **Reproducible.** Bounded inputs, recorded module versions and weights,
  stable reports — a rerun over the same evidence is byte-stable.
- **Collaborative by construction.** Ranking modules are small and
  independently reviewable — a natural unit for multi-company contribution.

## The ask

1. **Feedback on ranking signals.** What should rank up? Candidates in
   flight: maintainer-authored, CI-signature matches, model popularity,
   accelerator impact.
2. **A read-only credential path.** A GitHub App installation (or
   equivalent) with Issues / Pull requests / Checks read for the target
   repositories, so the playbook is not starved by anonymous rate limits.
3. **Module contributions.** Pick a ranking signal, implement the adapter,
   send a PR.
4. **A home under `vllm-project`.** Endorse transferring this repository to
   `vllm-project/sig-ci-agent-workspace` (see "Proposed home" above) so the
   SIG owns the foundation.

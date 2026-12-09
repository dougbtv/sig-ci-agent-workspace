# Proposal: Collaborative agentic workflows for vLLM CI

- **Status:** Draft — open for review
- **Author:** Doug Smith ([@dougbtv](https://github.com/dougbtv))

## Proposal

Developing agentic capabilities for vLLM CI today tends to happen in
fragments: individual contributors maintain personal scripts, prompts, and
one-off automation across separate repositories and execution environments.
Useful work is hard to discover, hard to review, and hard to reuse. Anyone
who wants to try an agent-assisted workflow has to rebuild the surrounding
infrastructure — execution, credentials, logging, safety boundaries —
before the actual work begins.

This proposal is about establishing a shared foundation so that agentic
workflows can be developed the way the project develops everything else:
as community-owned, reviewed, versioned assets.

The proposal separates three layers:

1. **Collaboration layer** — a shared, community-owned repository of
   agentic workflows, skills, and supporting assets, with normal upstream
   contribution and review practices.
2. **Execution layer** — a common mechanism for executing those workflows
   in a controlled, auditable, portable environment.
   [Crucible](https://github.com/neuralmagic/crucible) is the proposed
   initial implementation of this layer.
3. **Application layer** — individual workflows that solve problems for
   the SIG. The existing issue-triage playbook (see
   [Illustrative implementation](#illustrative-implementation)) is one
   example.

This RFC concerns the first two layers. The third demonstrates what they
enable; any individual workflow is replaceable without changing the
proposal.

The SIG's previously identified use cases — PR review assistance, backlog
ranking, correlating CI failures with community reports — motivate the
foundation, but do not define its architecture.

## Decisions requested

This RFC asks the SIG to consider:

1. Should we establish a shared home for collaboratively developed agentic
   workflows?
2. Should we establish a common execution mechanism for those workflows?
3. Is Crucible a suitable initial implementation of that execution
   mechanism?
4. What ownership, governance, and contribution model makes sense for the
   upstream community?

Agreement on the collaboration model is deliberately separable from
agreement on Crucible specifically.

## Portability charter

The assets in this repository should cause no vendor-specific lock-in.
Workflows are developed as engine-agnostic cores — agent skills,
deterministic scripts, and documentation — that any contributor can run
under the execution mechanism of their choice. Engine-specific execution
manifests (such as Crucible playbooks) may live alongside a workflow as
optional adapters; the first adapter maintained here is Crucible, and it
is one option, not a requirement. A workflow that cannot run without a
particular vendor's runtime is a bug in that workflow.

## Non-goals

This proposal does not:

- Replace existing CI dashboards, triage tools, or automation. Existing
  tooling is a potential input to, and integration point for, agentic
  workflows — including as a source of evidence — not a competitor.
- Establish a canonical triage report or ranking methodology.
- Require all CI automation to become agentic. Deterministic automation
  remains preferable for many tasks.
- Mandate a model or provider.
- Grant agents autonomous write access to upstream resources.
- Make acceptance of the platform contingent on acceptance of any
  particular example workflow.

## Contributor experience

What collaboration would look like in practice:

1. A contributor identifies a useful task — say, characterizing flaky
   tests.
2. They develop a versioned playbook or reusable skill and submit it for
   community review through a normal pull request.
3. Other contributors inspect, modify, extend, or reuse it.
4. An operator executes the workflow through the common execution
   infrastructure, with credentials managed by the platform rather than
   embedded in the workflow.
5. Results and execution metadata are available for inspection.

The benefit over individually maintained agent scripts: shared review,
reuse, uniform safety and credential handling, and inspectable execution —
in exchange for the maintenance cost of a shared repository and
conventions. We believe that trade is favorable; this RFC is the mechanism
for deciding it together.

## Execution: Crucible as the first adapter

Execution is pluggable. The first adapter maintained in this repository is
[Crucible](https://github.com/neuralmagic/crucible), which runs agent jobs
as **playbooks**: versioned workflow graphs of deterministic command stages
wrapped around isolated model-judgment stages, dispatched to controlled
compute with broker-managed credentials and explicit bounds (cost, time,
network egress). Runs are auditable; agents reason over frozen evidence
and never hold live credentials.

Two ownership distinctions matter:

- Workflow assets would be **community-owned** in the shared repository.
- The execution infrastructure is **initially operated by Red Hat**.

Portability of the workflow format is a design objective. Today, execution
outside the current controller is not yet demonstrated, and we state that
plainly: what exists now is a working implementation under one operator,
not a proven multi-operator platform. The collaboration model does not
depend on any particular operator — a compatible execution mechanism could
replace this one without invalidating the shared assets.

## Illustrative implementation

To show the layers are real, this repository contains a working example:
`sig-ci-upstream-triage`, a read-only workflow that triages upstream
issues:

```text
scan -> triage[item] -> roundup -> rank -> validate
```

It demonstrates that a workflow can be represented as reviewable, versioned
assets; that deterministic tooling and agent judgment compose; that
components such as ranking modules can be independently contributed and
improved; and that execution can be bounded and read-only. A sample run
over `vllm-project/vllm` issues, with the resulting ranked report, is
published here:
[sample ranked report](https://gist.github.com/dougbtv/b1285e184496ea7e21a9924cef7a4d78).
Implementation: [`workflow.star`](../../workflow.star),
[`scripts/`](../../scripts/), [`skills/triage-item`](../../skills/triage-item/).

The quality of this particular report is not the point of the example; the
structure is. Ranking design details are in the
[appendix](#appendix-modular-ranking).

## Potential applications

If the foundation exists, candidate workflows include:

- PR review assistance.
- CI failure investigation.
- Correlating CI failures with community issue reports.
- Flaky test characterization.
- Backlog analysis and ranking.
- Regression investigation.
- Release readiness analysis.
- Reusing evidence produced by existing CI tooling (dashboards, logs) as
  agent input.

Only the issue-triage example exists today; the rest are illustrations of
scope, not commitments.

## Design principles

- **Community ownership and contribution** — workflows are normal upstream
  assets: reviewed, versioned, reusable.
- **Composability** — small components (skills, modules) over monoliths.
- **Model independence** — the workflow contract does not mandate a model
  or provider.
- **Portability** — workflow assets should outlive any particular
  execution mechanism.
- **Least privilege** — read-only by default; credentials brokered, never
  held by agents; no autonomous writes.
- **Reviewability and provenance** — runs record what executed, with what
  inputs, and on what evidence.
- **Determinism where appropriate** — collection, aggregation, and
  validation are deterministic command stages. Deterministic stages are
  reproducible; model-judgment stages may produce different results across
  runs and are labeled as such.
- **Incremental adoption** — the foundation must be useful at small scale
  (one workflow, one operator) and grow from there.
- **Interoperability** — existing CI tooling is an input and integration
  point, not an obstacle.

## The ask

1. **Agreement in principle** that a shared, collaboratively developed
   agentic workflow ecosystem would benefit the SIG.
2. **A home.** We propose transferring this repository to
   `vllm-project/sig-ci-agent-workspace` as the initial shared home (a
   GitHub transfer preserves history and redirects existing links), with
   governance the SIG shapes.
3. **Feedback on the execution architecture** — including whether Crucible
   is a suitable initial implementation.
4. **Initial security and operational boundaries** — read-only first,
   brokered credentials, explicit egress bounds.
5. **Interested contributors and candidate workflows** — what would you
   want to build first?

Credential provisioning for specific workflows, ranking signals, and
individual module contributions are implementation-level follow-ups, not
decisions this RFC asks for.

## Next steps

- Review and iterate on this proposal here.
- Select the repository home and ownership model.
- Validate the execution architecture with a second workflow beyond
  triage.
- Identify initial contributors and candidate workflows.

## Open questions

- Repository ownership and governance.
- Workflow review and contribution conventions.
- Execution infrastructure ownership and operational burden.
- Credential and security boundaries.
- Model access and token funding.
- Portability between execution environments.
- Integration with existing CI tooling.
- Criteria for evaluating whether the shared foundation is delivering
  value.

## Appendix: modular ranking

Prioritization in the illustrative triage workflow is a set of small,
independent ranking modules over the frozen scan dossier, not a hardcoded
score. Each module implements a common adapter contract — per-item score,
evidence citation, weight — and is selected and weighted per launch via
configuration, so modules can be added, tuned, or removed without workflow
changes. Reports record module identity, version, weights, and per-item
evidence, so any ranking is explainable.

The first module, **rank-by-maintainer**, scores items by the author's
contribution standing in the repository — commit count among the top
contributors, frozen into the dossier by the scanner. Items from
long-standing maintainers are likely high-signal, and the report says why
each item ranked where it did.

Planned modules: correlating CI failure signatures with issue reports,
model-popularity weighting, and accelerator weighting. Implementation:
[`scripts/triage_rank.py`](../../scripts/triage_rank.py).

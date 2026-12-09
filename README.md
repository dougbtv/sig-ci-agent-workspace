# SIG CI agent workspace

This repository is a small, public starting point for reproducible SIG CI agent work. It
keeps a version-controlled inventory and deterministic read-only automation here while each
upstream project remains an independent checkout under the ignored `repos/` directory.

The workspace deliberately contains no credentials, model choice, or agent-harness
configuration. Those belong to the operator or execution environment. Nothing here pushes to
or otherwise mutates a remote repository.

## Charter

- **No vendor lock-in.** Workflow assets are developed as engine-agnostic
  cores (skills, scripts, docs) and should remain portable to any execution
  mechanism.
- **Execution adapters are optional.** Engine-specific manifests may live
  alongside a workflow. Crucible is one option — the first adapter maintained
  here — not a requirement. A workflow that cannot run without a particular
  vendor's runtime is a bug in that workflow.

## Starter repositories

`repositories.tsv` declares:

- `https://github.com/vllm-project/vllm`
- `https://github.com/vllm-project/ci-infra`
- `https://github.com/vllm-project/vllm-omni`

The inventory is intentionally simple: one tab-separated `name` and `url` pair per line.

## Bootstrap and inspect

```sh
./bin/bootstrap
./bin/status
```

`bootstrap` is idempotent. It clones missing repositories, fetches existing checkouts, and
fast-forwards a clean checked-out branch only when its configured upstream can be advanced
without a merge. It never resets, cleans, force-checks-out, or overwrites local work. A dirty,
detached, diverged, or otherwise locally managed checkout is fetched and left in place.

Both commands accept `INVENTORY_FILE` and `REPOS_DIR` overrides. The tests use those overrides
with local fixture repositories, so they do not need network access.

## Read-only Crucible upstream triage

The dispatched `sig-ci-upstream-triage` playbook uses GitHub API evidence; it
does **not** require repository mounts or clones. Public reads work without a
credential when the target permits them. When GitHub requires authentication,
the controller may project Doug's short-lived no-scope public-reader token as
broker-only `GITHUB_PUBLIC_READER_TOKEN` for deterministic workflow commands.
Isolated agents receive neither the token nor GitHub egress. The capability
boundary remains deterministic collection and reporting, frozen-dossier agent
judgment, and no external writes.

```text
scan -> triage[item] -> roundup -> rank -> validate
```

Launch parameters are one allowlisted repository (`owner/name` from
`repositories.tsv`), `kind` (`issues` or `pull_requests`), `limit` (1–8),
optional issue `label`, and `ranking` (module selection; see below). `scan`
validates them from `CRUCIBLE_INPUTS_FILE`, caps requests and response sizes,
writes `CANDIDATES.json`/`SCAN.md`, lists issues through the search endpoint
restricted to `is:issue` (the issues endpoint interleaves bot-updated pull
requests that crowd the recently-updated window), and freezes bounded
contributor standings into the dossier. Each advisory
agent receives only that captured dossier and writes `TRIAGE.md`;
deterministic stages then assemble, rank, and validate `REPORT.md`. Failed
advisory items remain visible as omitted.

All GitHub operations are GET-only. The scanner never persists, prints,
captures, or passes the token to an agent.

## Modular ranking

`rank` is a deterministic stage over the frozen scan dossier: small,
independent ranking modules that each return a per-item score and an evidence
citation. The `ranking` launch parameter selects and weights them as
comma-separated `module=weight` pairs (the weight is optional and must be
positive); an empty string disables ranking. Adding, tuning, or removing a
module per launch is configuration only — no graph change. Module identity,
version, and weight, and every per-item score and evidence citation, are
recorded in `RANKING.json` and the final `REPORT.md`, so a ranked result is
explainable and reproducible.

The first module, `rank-by-maintainer` (v1), ranks items by the author's
commit count among the top hundred contributors the scanner froze into the
dossier (`GET /repos/{owner}/{repo}/contributors`). Agents never fetch ranking
evidence; only the scanner collects it.

The playbook never posts, comments, labels, closes, merges, or pushes. Its
declared draft-PR output count is zero; the reader token remains broker-only.
The old repository-inventory scripts remain useful local operator tools.

Compile the Starlark graph without running it:

```sh
crucible plan compile-workflow --file workflow.star
```

When using the source checkout at `../crucible`, substitute its locally built `crucible`
binary or run the equivalent Cargo command from that checkout.

## Validation

```sh
./tests/check.sh
sh -n bin/bootstrap bin/status tests/check.sh
python3 -m py_compile scripts/repo_inventory.py \
  scripts/inventory-report.py scripts/validate-report.py \
  scripts/triage_common.py scripts/triage_scan.py \
  scripts/triage_roundup.py scripts/triage_rank.py \
  scripts/triage_validate.py
```

`tests/check.sh` builds disposable local Git remotes and verifies initial clone, idempotent
rerun, safe fast-forward update, preservation of a dirty checkout, status output, report
generation, and report validation.

## License

Apache License 2.0, consistent with the surrounding vLLM project ecosystem. See `LICENSE`.

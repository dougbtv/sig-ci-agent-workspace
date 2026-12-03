# SIG CI agent workspace

This repository is a small, public starting point for reproducible SIG CI agent work. It
keeps a version-controlled inventory and deterministic read-only automation here while each
upstream project remains an independent checkout under the ignored `repos/` directory.

The workspace deliberately contains no credentials, model choice, or agent-harness
configuration. Those belong to the operator or execution environment. Nothing here pushes to
or otherwise mutates a remote repository.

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
the controller may project the managed `agentops-github-app` bundle as the
broker-only `AGENTOPS_GITHUB_APP` environment variable for deterministic
workflow commands. The scanner mints one short-lived installation token in
memory, narrowed to the selected allowlisted repository; isolated agents
receive neither the bundle, PEM, JWT, token, nor GitHub egress. The capability
boundary remains deterministic collection and reporting, frozen-dossier agent
judgment, and no external writes.

```text
scan -> triage[item] -> roundup -> validate
```

Launch parameters are one allowlisted repository (`owner/name` from
`repositories.tsv`), `kind` (`issues` or `pull_requests`), `limit` (1–8), and
optional issue `label`. `scan` validates them from `CRUCIBLE_INPUTS_FILE`, caps
requests and response sizes, writes `CANDIDATES.json`/`SCAN.md`, and filters PRs
out of GitHub's issues endpoint. Each advisory agent receives only that captured
dossier and writes `TRIAGE.md`; deterministic stages then assemble and validate
`REPORT.md`. Failed advisory items remain visible as omitted.

The bundle supplies the public App ID and PEM; `github_app_id` is only a
fallback for a legacy PEM-only bundle. The only POST is GitHub's
installation-token exchange; all repository-data operations are GET-only. The
scanner never persists, prints, captures, or passes on the bundle, PEM, JWT, or
minted token.

The playbook never posts, comments, labels, closes, merges, or pushes. Its
declared draft-PR output count is zero; the App bundle and minted token remain
broker-only.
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
  scripts/triage_roundup.py scripts/triage_validate.py
```

`tests/check.sh` builds disposable local Git remotes and verifies initial clone, idempotent
rerun, safe fast-forward update, preservation of a dirty checkout, status output, report
generation, and report validation.

## License

Apache License 2.0, consistent with the surrounding vLLM project ecosystem. See `LICENSE`.

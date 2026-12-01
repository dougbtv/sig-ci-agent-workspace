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

## Read-only Crucible smoke playbook

The command-only playbook has two deterministic tasks:

1. `inventory` reads the declared inventory and attached Git checkouts, then writes `REPORT.md`.
2. `validate` independently reconstructs the expected report and checks it byte-for-byte.

Run it with the absolute checkout directory supplied by the environment:

```sh
SIG_CI_REPOS_DIR="$PWD/repos" \
  crucible check --manifest crucible.toml

SIG_CI_REPOS_DIR="$PWD/repos" \
  crucible plan run --manifest crucible.toml --max-cost 1 --max-time 5m
```

The playbook declares no model, harness, credential, egress, or remote write. Its commands use
Git only for read operations. Missing repositories are reported as `missing`; run
`./bin/bootstrap` when all three checkouts are wanted.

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
  scripts/inventory-report.py scripts/validate-report.py
```

`tests/check.sh` builds disposable local Git remotes and verifies initial clone, idempotent
rerun, safe fast-forward update, preservation of a dirty checkout, status output, report
generation, and report validation.

## License

Apache License 2.0, consistent with the surrounding vLLM project ecosystem. See `LICENSE`.

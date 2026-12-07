#!/bin/sh
set -eu

root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT HUP INT TERM

git_init_main() {
    directory=$1
    git init -q --initial-branch=main "$directory"
    git -C "$directory" config user.name "SIG CI test"
    git -C "$directory" config user.email "sig-ci-test@example.invalid"
}

git_init_main "$tmp/source"
printf 'one\n' > "$tmp/source/data.txt"
git -C "$tmp/source" add data.txt
git -C "$tmp/source" commit -q -m initial
git clone -q --bare "$tmp/source" "$tmp/origin.git"
git -C "$tmp/source" remote add origin "$tmp/origin.git"

printf 'fixture\t%s\n' "$tmp/origin.git" > "$tmp/repositories.tsv"

INVENTORY_FILE="$tmp/repositories.tsv" REPOS_DIR="$tmp/repos" "$root/bin/bootstrap"
first=$(git -C "$tmp/repos/fixture" rev-parse HEAD)
INVENTORY_FILE="$tmp/repositories.tsv" REPOS_DIR="$tmp/repos" "$root/bin/bootstrap"
test "$(git -C "$tmp/repos/fixture" rev-parse HEAD)" = "$first"

printf 'two\n' >> "$tmp/source/data.txt"
git -C "$tmp/source" commit -qam second
git -C "$tmp/source" push -q origin main
second=$(git -C "$tmp/source" rev-parse HEAD)
INVENTORY_FILE="$tmp/repositories.tsv" REPOS_DIR="$tmp/repos" "$root/bin/bootstrap"
test "$(git -C "$tmp/repos/fixture" rev-parse HEAD)" = "$second"

printf 'local work\n' >> "$tmp/repos/fixture/data.txt"
printf 'three\n' >> "$tmp/source/data.txt"
git -C "$tmp/source" commit -qam third
git -C "$tmp/source" push -q origin main
INVENTORY_FILE="$tmp/repositories.tsv" REPOS_DIR="$tmp/repos" "$root/bin/bootstrap"
test "$(git -C "$tmp/repos/fixture" rev-parse HEAD)" = "$second"
grep -q 'local work' "$tmp/repos/fixture/data.txt"

status=$(INVENTORY_FILE="$tmp/repositories.tsv" REPOS_DIR="$tmp/repos" "$root/bin/status")
printf '%s\n' "$status" | grep -q 'fixture.*present.*main'

cp "$tmp/repositories.tsv" "$tmp/workflow-inventory.tsv"
mkdir "$tmp/workflow"
cp -R "$root/scripts" "$tmp/workflow/scripts"
cp "$tmp/workflow-inventory.tsv" "$tmp/workflow/repositories.tsv"
(
    cd "$tmp/workflow"
    SIG_CI_REPOS_DIR="$tmp/repos" ./scripts/inventory-report.py > result.json
    SIG_CI_REPOS_DIR="$tmp/repos" ./scripts/validate-report.py > validation.json
    grep -q '"repositories": 1' result.json
    grep -q '"validated": true' validation.json
    grep -q '| fixture | present | main |' REPORT.md
)

sh -n "$root/bin/bootstrap" "$root/bin/status" "$root/scripts/noop-agent.sh" "$root/tests/check.sh"
PYTHONPYCACHEPREFIX="$tmp/pycache" python3 -m py_compile \
    "$root/scripts/repo_inventory.py" \
    "$root/scripts/inventory-report.py" \
    "$root/scripts/validate-report.py" \
    "$root/scripts/triage_common.py" \
    "$root/scripts/triage_scan.py" \
    "$root/scripts/triage_roundup.py" \
    "$root/scripts/triage_rank.py" \
    "$root/scripts/triage_validate.py"

PYTHONPYCACHEPREFIX="$tmp/pycache" python3 "$root/tests/test_triage.py"

echo "all checks passed"

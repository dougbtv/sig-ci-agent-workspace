#!/bin/sh
# The current workflow contains no agent tasks. This deterministic backend keeps the pack
# self-contained without selecting a model or harness if an agent task is added accidentally.
echo 'this playbook does not define agent tasks' >&2
exit 1

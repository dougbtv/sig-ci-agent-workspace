# Proposals

This directory holds design and decision proposals for SIG CI agent work —
new workflows, ranking modules, credential paths, and collaboration models.

To propose something:

1. Add a Markdown file to this directory with a short, descriptive name
   (for example `agentic-ci-collaboration.md`).
2. Start it with a `# Proposal: <title>` heading and a small metadata block
   (`Status`, `Author`).
3. Open a pull request; review and iteration happen there.
4. Update the `Status` line as the proposal moves (Draft → Accepted /
   Rejected / Superseded). Accepted proposals stay here as the record of
   why.

The format is deliberately lightweight, following the pattern used by the
[Kubernetes Network Plumbing WG](https://github.com/k8snetworkplumbingwg/whereabouts/tree/master/doc/proposals).

The first proposal is
[`agentic-ci-collaboration.md`](./agentic-ci-collaboration.md): a shared
foundation for collaboratively developing, reviewing, and running agentic
CI workflows — the collaboration model, a common execution mechanism, and
its governance — with the issue-triage playbook as an illustrative
implementation.

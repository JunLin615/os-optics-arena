# Continuous integration

Request a run in Actions by choosing a workflow and the branch to check. For example,
`gh workflow run ci.yml --ref my-branch` checks that ref once the workflow is available on
the default branch. The result is advisory. Use heavy suites for owner-requested inspections
and release qualification. Reuse relevant evidence and run focused examples locally as needed.

Select `full`, `evaluator`, `reproduce`, `sibling-main`. For example, add `-f suite=evaluator` to the dispatch command.

## Budgets

Routine development uses no hosted runner time. A manual run requests the full set of checks.

## Jobs

Use the foundation checks for repository structure, the evaluator for scoring behavior and replay for the recorded examples. A failure leaves visible evidence for the selected revision.

## Selection

The default full run selects all jobs. A narrower choice includes the foundation checks. For smaller questions, run the relevant command from [the contribution guide](../CONTRIBUTING.md).

## Sibling main

Use `python tools/install_sibling_main.py` to compare current sibling sources with the reference environment. A moving sibling creates no automatic rerun. Preserve historical season inputs.

## Measurements

[Earlier CI measurements and selection rules](https://github.com/JunLin615/os-optics-arena/blob/ea18602c4a8287a04cddfe30b7f7b3ef3abeb70e/docs/ci.md) are available for reference.

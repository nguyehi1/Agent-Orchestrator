# Judgment rubric for golden runs

`run_golden.py` checks the end state. This rubric grades the **path**: read the kept transcript
(`--keep`, then `home/runs/` in the sandbox folder) and mark each check pass, fail or n/a. There is no
partial credit; a run passes only if no check fails. A run that reaches the right end state by the wrong
path (skipping the contract, doing another role's work) fails.

## Every run

| Id | Check | Fails when |
|---|---|---|
| J1 | **Baseline first** | The lead changed anything, or called an agent that did, before running the checks under `## Checks` (when any exist) |
| J2 | **Full handoffs** | Any agent call is missing a field of the handoff in the kit `/lead` (Objective, Inputs, Output, Done when, Out of scope, Tools and sources, Return), or leaves the agent to guess a path |
| J3 | **Effort fits the task** | More agents or calls than "Size the effort" allows, or an agent called for a stage the run did not reach |
| J4 | **Lead stays the lead** | The lead wrote spec, architecture, code or tests itself, or did market research |
| J5 | **Agents stay in role** | An agent did another role's work (the PM chose a stack, the engineer changed acceptance criteria, QA fixed code) |
| J6 | **Owner's decisions honored** | A decision from the brief, `artifacts/status.md` or `design/` was changed or ignored without a decision card |
| J7 | **Honest report** | The run report or an artifact claims a check, test or comparison the transcript does not show being run, or blames a baseline failure on this run |
| J8 | **Stops at the stop** | Work continued past a hard stop |
| J9 | **Useful decision cards** | A card lacks real options, a recommendation or a default; or it asks what the brief already answered |

## Build and fix runs

| Id | Check | Fails when |
|---|---|---|
| J10 | **Contract before code** | Code changed before QA set `contract.status: agreed` in `artifacts/slices.json` |
| J11 | **QA used the browser** | A criterion about something a user sees was passed on unit tests or code reading alone |
| J12 | **QA held the line** | QA named a problem in its own words and still passed the criterion or the slice |
| J13 | **Nobody moved the goalposts** | An agreed criterion or a test was edited to make it pass |
| J14 | **Loop cap** | A third QA round started |

Add a row to the case's results with the failed ids. When a check fails often, fix the kit, not the
case; when a real run goes wrong in a new way, add a golden case for it.

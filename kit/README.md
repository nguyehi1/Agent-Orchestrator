# Starter kit for new build projects

Draft agents, skills and templates for stamping a new build project's squad (HomeCrunch, CoffeeNext,
and later projects). They came from the Assessment library (version 0.8.0), where they were selected
per idea by a team-composition stage that has since been removed.

Status: **draft**. None of these agents has run on a real build yet.

| Folder | What | Copy into a project as |
|---|---|---|
| `agents/` | 14 build roles: product-manager, architect, engineer, qa-engineer, ux-designer, security-engineer, compliance-reviewer, devops-sre, tech-writer, mobile-engineer, data-ml-engineer, payments-engineer, trust-safety, growth-gtm | `.claude/agents/` |
| `skills/` | Playbooks the roles read: claim-tagging, compliance-screen, design-tests, threat-model, write-adr, write-user-stories | `skills/` (or `.claude/skills/`) |
| `templates/` | One template per build artifact (PRD, architecture, test plan, ...) | `templates/` |
| `constitution/` | Principles and glossary the roles read first | `constitution/` |

## Using it for a new project
1. Start small: product-manager, architect, engineer, qa-engineer. Add a specialist only when a task
   needs one (for example security-engineer when the project stores personal data).
2. Adapt each prompt to the project: stack, test command, folder layout. The drafts assume an
   `artifacts/` folder and read `assessment.md` from the project root.
3. Add a lead skill that follows the brief and run-report contract in the workspace `PLAN.md` (section 5).
   The kit's `/lead` (`project/.claude/skills/lead/`) already does: plan, spec, architecture, build and fix
   stages, effort sizing, a handoff template for every agent call, a baseline check run, a contract per
   story agreed by QA before code (`templates/slices.json`), QA-only pass/fail grading with evidence, and
   browser end-to-end checks.
   Project-specific playbooks go in the project's `skills/` and are listed in its `CLAUDE.md` under
   `## Project skills`; every kit agent reads them, so the agent files stay identical to the kit.
4. After the first build slice, copy the project's check commands into its `checks` in `projects.yaml`:
   the orchestrator re-runs only those after each run.
5. Market, benefit and metric questions do not belong to the squad: route them to Assessment's
   `/research` lane.

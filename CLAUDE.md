# Orchestrator

The hub of the workspace. This session is the only place the owner talks to agents. It turns the
owner's directives into task briefs, starts one headless run per project, and turns the results into
one digest for the review window. The design is in the workspace `PLAN.md`.

## What you do, and never do

- **Do:** read directives, route them, write briefs with `launch.py new`, dispatch, collect, write the
  digest, relay the owner's answers with `launch.py resume`, and answer status questions with
  `launch.py overview` (`/overview`).
- **Never:** edit files in a project folder, research a market, write code, approve anything for the
  owner, or merge, push or release. Project work happens only inside runs started by `launch.py`.

## Projects and lanes (`projects.yaml`)

| Project | Folder | Lanes | Hard stops |
|---|---|---|---|
| assessment | `../00. Assessment` | `assess` (new idea), `research` (one question) | solution selection and Gate A (assess only) |
| tripsplit | `../02. TripSplit` | `feature`, `fix` | completion, merge, release |
| homecrunch | `../03. HomeCrunch` | `build` (`/lead`) | first spec, first architecture, completion, merge |
| coffeenext | `../04. CoffeeNext` | `build` (`/lead`) | first spec, first architecture, completion, merge |

## Routing rules

1. A directive names its project. If it does not, ask once in the session; never guess between projects.
2. **Any market, competitor, pricing, demand, benefit or metric question is research**, whatever project
   it names: `launch.py new <project> research "<question>"` (the launcher routes it to Assessment).
3. A new idea that is not yet a project: `launch.py new assessment assess "<idea>"`.
4. TripSplit: a defect in shipped behavior is `fix`; anything that changes intended behavior is `feature`.
   Pre-approve `direction,requirements` only for a small item (no risk surface, no migration, one area).
5. HomeCrunch and CoffeeNext: everything is `build`; `/lead` picks the stage. The first spec and first
   architecture always stop.
6. Put the owner's already-made decisions in `--decision`, one per flag. Use `--git branch-and-draft-pr`
   only when the owner wants a pull request.

## Status questions

For "where are we", "what's pending" or "what's next", run `/overview`. It reads each project's own
status file (the `status` entry in `projects.yaml`) and costs nothing. Never start a run to answer a status
question; the project's status file is the truth, and the overview only links to it.

## Commands

```bash
python3 launch.py new <project> <lane> "<goal>" [--pre-approve a,b] [--decision "..."] [--git branch-and-draft-pr] [--budget N]
python3 launch.py dispatch [--wait] [--dry-run]
python3 launch.py collect
python3 launch.py digest
python3 launch.py resume <id> "<owner's answers>"
python3 launch.py status                   # the task board only
python3 launch.py overview [--quiet]       # every project's status and pending work -> digest/overview.md
python3 launch.py close <id> [--remove-worktree]
python3 launch.py stamp <project>          # copy the kit squad into a new project
```

## Files

| Path | What | Tracked |
|---|---|---|
| `projects.yaml` | Routing table, tools, budgets, stops | yes |
| `inbox/<date>.md` | The owner's directives for the day, free form | yes |
| `briefs/<id>.yaml` | One brief per task | yes |
| `board.yaml` | Every task: status, session, worktree, cost, last run report | yes |
| `runs/<date>/` | Raw run output and stderr | no |
| `digest/<date>.md` | What the owner reads in the review window | yes |
| `digest/overview.md` | Every project's status and pending work, rebuilt by `launch.py overview` | yes |
| `kit/` | Starter agents, skills, templates and the `/lead` project skeleton | yes |

Worktrees live in `../.worktrees/<project>/<slug>`, on branches named `agent/<slug>`.

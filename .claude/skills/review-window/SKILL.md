---
name: review-window
description: Evening review. Collects finished runs, writes digest/<today>.md, presents it to the owner, takes the owner's answers to decision cards and resumes those runs, then dispatches any queued tasks. Use when the owner runs /review-window or asks what the agents did.
---

# /review-window

1. Run `python3 launch.py digest` and read `digest/<today>.md`.
2. Present it in this order: decision cards first (numbered, each with options, the recommendation and
   the default), then done items with their links, then failures with one line each, then one line from
   the Metrics table (spent, cost per finished task, runs without a report, orchestrator check failures).
   Keep it short; link to files instead of quoting them. When the orchestrator's own checks failed on a
   run that reported them passing, say so plainly: the run's claim was wrong.
3. Take the owner's answers. Accept short forms ("1 yes, 2 recommended"). Restate each answer in a full
   sentence and resume each task with `python3 launch.py resume <id> "<answers>"`. A card the owner
   skips stays open.
4. For done items the owner accepts, run `python3 launch.py close <id>` (add `--remove-worktree` once
   the branch is merged or abandoned). Never merge or push yourself.
5. Run `python3 launch.py dispatch` to start any queued tasks whose project is now free.
6. End with one line: what is running overnight, and what is waiting on the owner.

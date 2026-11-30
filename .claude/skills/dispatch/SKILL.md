---
name: dispatch
description: Morning dispatch. Reads the owner's directives from inbox/<today>.md (or the message), turns each into a task brief with launch.py new following the routing rules in CLAUDE.md, shows the queue, then starts the runs. Use when the owner runs /dispatch or drops the day's directives.
---

# /dispatch

1. Read `inbox/<today>.md` if it exists, plus anything the owner wrote in the message. One directive per
   bullet or line.
2. For each directive, choose project and lane with the routing rules in `CLAUDE.md`. If a directive is
   ambiguous between projects, ask once for all ambiguous ones together; do not guess.
3. Create each task with `python3 launch.py new ...`. Carry the owner's words as the goal. Put any
   decision already stated in the directive in `--decision`. Give every task its finish line with
   `--done-when` (one checkable condition per flag) and what it must not touch with `--out-of-scope`
   (rule 7 in `CLAUDE.md`).
4. Show the queue in one short table (id, project, lane, goal, done when, pre-approved stops) and run
   `python3 launch.py dispatch --dry-run`. A finish line the owner did not state is marked "(proposed)".
5. Start the runs with `python3 launch.py dispatch`. Report which started and which wait for a busy project.
6. Do not wait for the runs. The owner reviews in the review window with `/review-window`.

---
name: overview
description: Where every project stands. Runs launch.py overview, which reads each project's own status file (TripSplit's roadmap, artifacts/status.md for kit projects, Assessment's idea states), the board and research answers, and writes digest/overview.md. Use when the owner runs /overview or asks for status, progress, what is pending, what is next, or "where are we".
---

# /overview

1. Run `python3 launch.py overview --quiet` and read `digest/overview.md`.
2. Present, in this order:
   - **Waiting on you** across all projects, numbered, so the owner can answer by number.
   - Per project, one or two lines: what is next up, and how many follow-up, backlog and parked items
     there are. Name the items only when the owner asks for a project's detail.
3. Link to `digest/overview.md` for the full list. Do not copy project files into the answer.
4. Never start a run to answer a status question. If the owner wants something done about an item,
   treat it as a directive and follow `/dispatch`.
5. If a project's status file is missing or looks stale (an old "last reviewed" date, items the owner
   says are done), say so in one line. Fixing it is project work: offer to queue a task for it.

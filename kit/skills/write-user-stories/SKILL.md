---
name: write-user-stories
description: Write prioritized, testable user stories with acceptance criteria. Use when turning requirements into stories for a PRD.
---

# Write user stories

## Format
`US-<n>` **As a** <specific user>, **I want** <goal>, **so that** <outcome>. Priority: must / should / could.

## Acceptance criteria
Use Given / When / Then. Each criterion must be observable and testable by someone who did not write it.

```
US-3 (must) As a seller, I want to relist an unsold item in one tap, so that I do not retype details.
  Given an unsold listing older than 7 days
  When the seller taps Relist
  Then a new listing is created with the same photos and price, and the old one is closed.
```

## Rules
1. One story = one user outcome. Split anything with "and".
2. The "so that" must name an outcome a metric could move; if it can't, question the story.
3. Include negative paths (errors, empty states, permissions) as their own stories or criteria.
4. Trace each *must* story to the success metric it serves.
5. Give stable ids; QA's traceability table and the engineer's notes cite them.

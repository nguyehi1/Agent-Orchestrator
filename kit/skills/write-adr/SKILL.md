---
name: write-adr
description: Write a short architecture decision record per key decision. Use when recording a technology, structure or trade-off choice.
---

# Write an ADR

One record per decision that is expensive to reverse or that others will question.

```
### ADR-<n>: <decision in a phrase>
Status: proposed | accepted | superseded by ADR-<m>
Context: the forces at play (requirements, constraints, team, budget). 2-4 sentences.
Options: 2-3 real alternatives with one line of pros/cons each.
Decision: what we chose and the deciding reason.
Consequences: what gets easier, what gets harder, what we must watch.
Revisit when: the trigger that would reopen this.
```

## Rules
1. Include a real alternative, including "do the simplest thing" where it is plausible.
2. Say the cost of the choice, not just its benefits.
3. Tag factual claims (`skills/claim-tagging/SKILL.md`).
4. Do not write ADRs for trivia; ten sharp records beat fifty vague ones.

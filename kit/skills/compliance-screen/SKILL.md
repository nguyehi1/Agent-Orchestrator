---
name: compliance-screen
description: Screen a software product for applicable laws, regulations and platform policies, and turn them into design requirements. Not legal advice. Use when reviewing money, personal data, minors, health or regulated domains.
---

# Compliance screen (not legal advice)

Purpose: identify which regimes plausibly apply, what each demands of the *product and design*, and
what needs a qualified professional.

## Walk these triggers
| Trigger | Regimes to consider (examples) |
|---|---|
| Holds or moves customer funds | Money transmission / payment-institution rules, KYC/AML, sanctions, consumer-protection |
| Takes card payments | PCI DSS (minimize scope by using a certified provider) |
| Personal data | GDPR / UK GDPR, CCPA/CPRA, data-subject rights, retention, breach notification, cross-border transfer |
| Users under 18 | COPPA, age-appropriate design codes, parental consent |
| Health data | HIPAA (US) or equivalents, sensitive-data rules |
| Finance / insurance / legal / education | Sector regulators and licensing |
| User-generated content | Platform liability regimes, notice-and-takedown, DSA (EU) |
| Distribution via app stores or platforms | Store policies, third-party API terms |

## For each applicable regime
1. State **why it applies** (the specific feature that triggers it).
2. State **what it requires of the product** (consent screens, data deletion, a licensed partner, limits).
3. Propose a **design or scope change** that reduces exposure (e.g. use a licensed payment provider that holds funds rather than the app).
4. Mark **what needs counsel**, ranked by consequence.

## Rules
1. Cite sources for legal claims (`skills/claim-tagging/SKILL.md`). Jurisdiction matters; ask or state the assumed one.
2. Raise the question rather than ruling on it. "May trigger money-transmitter licensing" beats a confident "this is legal."
3. Prefer scope changes over compliance programs when the product is early.

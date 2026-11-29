---
name: claim-tagging
description: Tag every factual claim as sourced, inferred or assumed, and keep assumptions testable. Use whenever writing research, analysis, estimates or recommendations.
---

# Claim tagging

Every non-trivial claim carries one tag:

| Tag | Meaning | Rule |
|---|---|---|
| `[S]` | Sourced | You read the source. The URL is on the same line. |
| `[I]` | Inferred | Your reasoning from stated facts. Show the reasoning in one clause. |
| `[A]` | Assumed | Not established. Must also be listed under **Assumptions** with a cheap test. |

## Examples
- `[S]` Competitor X charges $9/month for the basic plan. https://example.com/pricing
- `[I]` 200 sellers x 4 listings/month = 800 listings/month (from the stated seller count).
- `[A]` Sellers will tolerate a 5% fee. Test: ask 10 sellers what they pay on existing platforms.

## Rules
1. Numbers without a source are `[I]` or `[A]`, never bare.
2. Never invent a source, URL, quote or statistic. "Unknown" is a valid claim; say how to find out.
3. A paragraph of `[A]` claims is a signal to lower the artifact's `confidence`.
4. When a claim matters to the decision, prefer a cheap test over a longer argument.

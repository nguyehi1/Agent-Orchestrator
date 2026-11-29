# Glossary

| Term | Meaning |
|---|---|
| **Assessment** | `assessment.md`: the one-page owner-facing summary (bottom line, problem statement, validation, feasibility, benefits and estimation model, success metrics, decision conditions, needs-your-input). |
| **Package** | The finished project folder after Gate A approval: `idea.md`, `assessment.md`, `market-research.md`, `WIP/`. Nothing else. |
| **Gate A** | The human review after assessment: approve the benefits and success metrics, reshape, or kill. It does not staff a team or approve a build. |
| **Research answer** | One file in `projects/<project>/research/` answering one market, benefit or metric question for a project, written by the `/research` lane. |
| **Gate** | Any point where a human approves an artifact before dependent work starts. |
| **Tag** | A controlled-vocabulary label (`constitution/tags.yaml`) emitted by assessment agents; describes the idea's platform, domain, risks and capabilities for whoever builds it. |
| **Claim tags** | `[S]` sourced, `[I]` inferred, `[A]` assumed. |
| **JTBD** | Jobs-to-be-done: the progress a user is trying to make in a situation. |
| **PRD** | Product requirements document. |
| **ADR** | Architecture decision record: one short record per key decision (context, options, decision, consequences). |
| **North-star metric** | The single metric that best captures delivered value. |
| **Input metric** | A leading metric that moves the north-star. |
| **Guardrail metric** | A metric that must not get worse while optimizing the others. |
| **Baseline** | The current value of a metric, or the proxy used if the product is new. |
| **Definition of done (DoD)** | The checkable conditions an artifact must meet before handoff. |
| **Golden project** | A reference idea rerun through the whole assessment after any change; the regression suite. |
| **Working notes** | The numbered stage files in `WIP/`. Inputs to later stages; kept in the package as the decision record. `idea.md` and `market-research.md` are documents, not working notes: they ship with the package. |
| **Checkpoint** | The human pause after `idea.md` (problem and solution list) and `market-research.md`: the owner picks the solution to assess. |
| **Selected solution** | The one solution (or combination) from the list in `idea.md` that the rest of the assessment evaluates. |
| **Caveat** | A Skeptic finding carried into the assessment in plain language instead of triggering rework. |
| **Team root** | The folder containing `constitution/`, `skills/`, `templates/`; the base for paths in prompts. |

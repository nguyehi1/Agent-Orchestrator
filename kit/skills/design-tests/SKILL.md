---
name: design-tests
description: Derive a test plan and test cases from requirements, with traceability. Use when writing a test plan or test cases before or alongside implementation.
---

# Design tests from the spec

1. **Trace first.** List every requirement and user story id. Each must map to at least one test case; a story with no test is a gap to report.
2. **Pick the level** for each case: unit (logic), integration (components, data, APIs), end-to-end (user flows), manual/exploratory (UX, edge feel).
3. **For each story derive cases** from its acceptance criteria, then add: boundary values, empty/maximum inputs, invalid input, permission denied, concurrency or retry, failure of a dependency.
4. **Money, auth and data-loss paths** always get negative and abuse cases.
5. **State preconditions and data.** A case someone else cannot run is not a case.
6. **Exit criteria** are numeric where possible: pass rate, open defects by severity, coverage target.
7. **Write tests from the spec, not from the code.** If the spec is ambiguous, raise it to the PM; do not guess to match the implementation.

Report format for results: counts by level, coverage, defects (id, severity, description, status), untested areas and residual risk, and a ship / do-not-ship call with the reason.

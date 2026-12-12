# 2. Requirement Analysis

**Word budget:** 300

## Brief asks

> Discuss functional requirements such as data loading, cleaning, SQL storage and querying, filtering, CRUD operations, visualisation, algorithmic analysis, and exporting. Discuss non-functional requirements such as usability, maintainability, efficiency, reliability, scalability, error handling, and readability.

## Points to cover

- [ ] Functional requirements: point to docs/requirements_moscow.md, why MoSCoW
- [ ] Non-functional: usability, maintainability, efficiency, reliability, scalability, error handling, readability
- [ ] What was deliberately marked Won't, and why

## Notes

<!-- Bullet points added as each feature is finished: decision, why, alternative rejected. -->

- 2026-12-12 Reprioritised before coding: config file, activity logging and indexes moved
  from Should to Must (M32–M34). Why: every class depends on them (paths, error logging,
  schema), so leaving them as Shoulds meant hard-coding paths first and rewriting later.
  Rejected: strict MoSCoW order by item number. Shows MoSCoW sets priority but not
  dependencies, so a separate work order was added.
- Work order follows class dependencies (load → clean → database → repository → graph →
  analytics → charts/export → menu); `ItemGraph` is built before analytics because it answers
  M18 and M19.

## Evidence

<!-- Screenshot paths, test output, SQL with results, chart paths. -->

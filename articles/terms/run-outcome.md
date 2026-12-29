---
id: run-outcome
article_kind: term
title: run outcome
audience:
- algo
- code
- consumer
field_key: run_outcome
---

Graded once by the run's own pipeline: `success`, `finished_with_errors` (it completed, but errors
were logged), `failed` (units failed, or the session ended in an emergency) or `crashed` (the
process did not complete). The exit code says the same. See
[Warnings & Errors](../../docs/architecture/warnings_errors_tiers.md).

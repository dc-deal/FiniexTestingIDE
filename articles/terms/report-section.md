---
id: report-section
article_kind: term
title: report section
qualifier: served as a route segment and in a run's `artifacts`
audience:
- algo
- code
short_text: >-
  One part of a run's report: `trade-history`, `portfolio`, `booking-periods` and the rest.
---

Which sections a run holds depends on its pipeline, so `artifacts` is read before a section is asked
for. Not to be confused with a *passage*, the unit the documentation search returns. See
[Reporting Pipeline](../../docs/architecture/reporting_pipeline.md).

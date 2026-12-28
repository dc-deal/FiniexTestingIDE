---
id: activity
article_kind: term
title: activity
audience:
- algo
- code
short_text: >-
  Two meanings, always qualified by where it stands.
---

*Something running on the machine*: a backtest, a sweep, an AutoTrader session, an import, a
discovery cache build, the test suite or the API server, entered in the machine's activity list
while it runs and keyed by its own `activity_id` (`activity_kind`, `activity_state`,
`activity_label` on `/api/v1/activities`). An activity can be a run, but it is not one: an import or
the test suite writes no run, and an `activity_state` is not a run outcome. And *how busy a market
was* — the activity measure of a bar or a profile (`primary_activity_metric`, a bar's tick count).
See [What runs on this machine](../../docs/architecture/activity_registry.md).

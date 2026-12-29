---
id: worker-decision-tracking
article_kind: term
title: worker/decision tracking
qualifier: '`worker_decision_tracked`; the switch is `performance_tracking.worker_decision_tracking`'
audience:
- algo
- code
- consumer
short_text: >-
  Whether a run unit timed its workers and counted its decisions.
served_document: worker-decision
served_heading: '`worker_decision_tracked` is the field to branch on'
---

Off by default in a backtest, because the tracker sits on the hot path. Untracked, those counters
are null in every report — the logic still decided on every tick, nobody counted it — while the
logic's name and the processed ticks are known either way.

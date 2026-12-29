---
id: execution-time
article_kind: term
title: execution time
audience:
- algo
- code
- consumer
short_text: >-
  How long a run or one of its units took in real time: `execution_time_ms` for a scenario,
  `execution_time_s` for a whole backtest run.
served_document: scenario-details
served_heading: 'What the scenario did'
---

Measured on the machine, like the *wall clock*, never in market time. It says nothing about how much
market time was processed — that is the *tick timespan* — and it is never a point in time: when an
order's event happened is its *event time*.

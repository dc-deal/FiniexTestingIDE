---
id: canonical-clock
article_kind: term
title: canonical clock
audience:
- algo
- code
short_text: >-
  The one clock a decision logic, a worker and the execution layer read: `get_current_time()`.
---

It is the stamp of the *instant* being run, on the receipt axis, and never goes back: in a backtest
the recorded arrival of the instant's ticks; in an AutoTrader session the wall clock at arrival
live, and in a mock session's replay its recorded arrival — between two ticks the last one plus the
real time since, so a mock session stays in replay time. A timer's instant takes its due time. See
*ts_init* (on a loop event), *wall clock*, and
[Live Execution](../../docs/architecture/live_execution_architecture.md#canonical-clock--the-sessions-timeline-360-461).

---
id: wall-clock
article_kind: term
title: wall clock
audience:
- algo
- code
short_text: >-
  The machine's clock.
---

It stamps when WE did or saw something (`ts_init`, a run's `start_time`) and measures durations — on
its monotonic form, because the wall clock itself can step backwards. Never the time a decision
reads — that is the *canonical clock*. Where the one enters the other is in
[Live Execution](../../docs/architecture/live_execution_architecture.md#canonical-clock--the-sessions-timeline-360-461).

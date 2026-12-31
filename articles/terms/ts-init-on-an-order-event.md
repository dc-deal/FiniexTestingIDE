---
id: ts-init-on-an-order-event
article_kind: term
title: ts_init
qualifier: on an order event
audience:
- algo
- code
- consumer
short_text: >-
  When this process saw the step, on the machine's clock.
served_document: order-events
served_heading: 'Times and durations'
---

That is the *wall clock*. Live only; empty in a backtest, which has to come out the same every time
it runs. Kept beside the step's own time on the *canonical clock*, never in its place.

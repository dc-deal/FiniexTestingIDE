---
id: session-end-order-outcome
article_kind: term
title: session-end order outcome
qualifier: '`on_session_end_order_outcome`, `SessionEndOrderOutcomeEvent`'
audience:
- algo
- code
code: python/framework/types/decision_event_types.py::SessionEndOrderOutcomeEvent
short_text: >-
  How an order a strategy sent from `on_session_end` ended: `executed`, `rejected`, `undelivered`,
  `unaccounted`, `cancelled` (withdrawn) or `expired`, told once after the session-end event, in a
  backtest as in a session (#642).
---

Not the *run outcome*, which grades how the whole run ended.

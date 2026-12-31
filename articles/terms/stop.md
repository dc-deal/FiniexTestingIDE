---
id: stop
article_kind: term
title: stop
audience:
- algo
- code
short_text: >-
  Never used alone where its meanings could meet.
---

A *stop order* rests until the price crosses its *stop trigger*. A *session's stop* is how an
AutoTrader session ends on a signal or on its strategy's request; its settings are a profile's
`shutdown` block, and the findings about them carry that word (`shutdown_…`) so that they cannot be
read as a stop order's. A *hard stop* is the circuit breaker ending a session at EMERGENCY severity,
which does not wait for the orders *on their way*.

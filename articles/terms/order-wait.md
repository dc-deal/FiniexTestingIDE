---
id: order-wait
article_kind: term
title: order wait
qualifier: '`order_wait_s`, `Order wait` on a stop''s panel'
audience:
- algo
- code
short_text: >-
  How long a *session's stop* waits for the orders *on their way* before it books them unaccounted.
---

Shorter under a declared *kill*. One bound covers what the logic sends from the session-end event as
well. Not the fill timeout, which does not act once a stop is under way. See
[Unattended operation](../../docs/autotrader/unattended_operation.md#a-stop--what-it-waits-for-and-the-kill-it-has-to-fit-under).

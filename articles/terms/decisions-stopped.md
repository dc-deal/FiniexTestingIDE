---
id: decisions-stopped
article_kind: term
title: decisions stopped
audience:
- algo
- code
short_text: >-
  What a *session's stop* says once it began: no tick reaches the decision logic any more.
---

Not "no new orders": a hook can still send one during the wait for the orders on their way, under
the same bound. See
[Unattended operation](../../docs/autotrader/unattended_operation.md#a-stop--what-it-says-while-it-runs).

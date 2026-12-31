---
id: kill
article_kind: term
title: kill
qualifier: '`supervisor_kill_after_s`, `Kill` on a stop''s panel'
audience:
- algo
- code
short_text: >-
  The supervisor's end of a session's stop: what it sends once the period after its signal is over,
  which the process cannot catch and is never told in advance.
---

Not the session's own act, and not a venue's kill switch, which cancels orders and blocks new ones.
Once the declared time has gone by the panel reads it `overdue`; a stop no signal asked for, a
strategy's own end, keeps to the same time with no kill coming, `not signalled`. See
[Unattended operation](../../docs/autotrader/unattended_operation.md#a-stop--what-it-waits-for-and-the-kill-it-has-to-fit-under).

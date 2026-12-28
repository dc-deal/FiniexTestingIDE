---
id: ts-event-on-a-loop-event
article_kind: term
title: ts_event
qualifier: on a loop event
audience:
- algo
- code
short_text: >-
  The source stamp of an event, in UTC epoch milliseconds: a tick's venue stamp, a timer's due
  instant.
---

No pipeline orders the loop's timeline by it since #460 and #461; a backtest falls back to it only
for a tick whose file recorded no arrival it can trust. Not the order history's *event time*, which
is a row's instant on the *canonical clock*. See *ts_init*.

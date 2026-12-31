---
id: ts-init-on-a-loop-event
article_kind: term
title: ts_init
qualifier: on a loop event
audience:
- algo
- code
short_text: >-
  The receipt stamp of an event, in UTC epoch milliseconds: when this process received or made it —
  live, the wall clock as a tick's message was parsed or an answer landed; a tick's collection stamp
  in a backtest and a replay, or its *ts_event* where none was recorded or data preparation cleared
  one it cannot trust.
---

Set in a backtest too, from the recorded data, unlike the order event's, and an archived tick's is
the recording collector's. Both pipelines order the loop's timeline by it — a backtest by the
receipt it recorded (#460), a session by its own receipt (#461). See *ts_event*.

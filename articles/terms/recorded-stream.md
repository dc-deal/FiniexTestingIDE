---
id: recorded-stream
article_kind: term
title: recorded stream
qualifier: '`stream_kind`, `stream_name` on a unit''s recorded-streams timeline'
audience:
- algo
- code
- consumer
short_text: >-
  A stream a run records over time for one of its units — a session, or one scenario of a backtest —
  and serves by time window, such as its state frames or its *indicator series*.
served_document: recorded-streams
served_heading: 'The timeline'
---

Algo events and a strategy's tables are to join. Not the run list's *stream files*, which names
files, and not the producer's *stream state*. See
[recorded streams](../../docs/consumer/recorded-streams.md).

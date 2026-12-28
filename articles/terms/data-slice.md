---
id: data-slice
article_kind: term
title: data slice
qualifier: '`DataSliceEvent`'
audience:
- algo
- code
code: python/framework/types/loop_types/loop_event_types.py::DataSliceEvent
short_text: >-
  The ticks of one *instant*, as one event of the loop core: in a backtest and in a mock session's
  replay, the ticks that arrived in one millisecond (#460); live, every arrival that waited on the
  queue when the loop took it, which can span several venue messages under one stamp (*backlog
  coalescing*, #461).
---

The broker path and the bars see each tick, the algo computes once, on the newest. A sweep through
the book prints several trades with one stamp, and as one slice the broker path still sees each of
them while the algo computes once. See
[Loop Event Tests](../../docs/tests/framework/loop_events_tests.md).

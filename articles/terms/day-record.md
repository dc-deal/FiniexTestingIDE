---
id: day-record
article_kind: term
title: day record
audience:
- algo
- code
short_text: >-
  One trading day of a session's stream, sealed when the day ends: an immutable parquet file in the
  run's `days/<day>/` folder, holding every line of the day as it was written, at the path the
  stream has in the run (`days/20261102/io/order_events.parquet`).
---

The stream's own file holds the running day. A backtest writes none. See
[Day Records](../../docs/architecture/run_stream_day_records.md).

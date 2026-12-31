---
id: tick-timespan
article_kind: term
title: tick timespan
audience:
- algo
- code
- consumer
short_text: >-
  The market time a unit actually processed, from its first to its last processed tick
  (`tick_timespan_seconds`).
served_document: run-summary
served_heading: 'Two timespans, and they answer different questions'
---

MEASURED, where the *data window* is DECLARED: a tick-limited scenario or a quiet market ends
earlier than its window. On a run it is the units' spans COVERED together — a stretch two scenarios
share counts once — and `tick_timespan_total_seconds` is their sum, the work.

---
id: stream-files
article_kind: term
title: stream files
qualifier: '`stream_files` on the run list'
audience:
- algo
- code
- consumer
short_text: >-
  The files a run keeps beside its report artifacts and that the API serves while it runs — such as
  the order-event stream, which a live session writes as it runs and a backtest with its report, or
  a session's state frames.
served_document: runs
served_heading: '`stream_files` — the run''s streams'
---

A backtest's state frames and indicator series are not among them: the list names one file per run,
and those are one per scenario, found on the scenario's *recorded streams*. Kept apart from
`artifacts`, whose emptiness marks a run that never reached its report. A session's other records —
its warmup history, its tick stream record — are neither: listed nowhere on the run list. The run
store declares which of its *entry members* are stream files. Not the producer's stream (see *stream
state*).

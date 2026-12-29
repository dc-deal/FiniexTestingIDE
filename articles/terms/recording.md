---
id: recording
article_kind: term
title: recording
qualifier: '`recording` wherever a unit''s state frames are served'
audience:
- algo
- code
- consumer
short_text: >-
  Whether a unit is still recording its state frames, as the route judges it when it answers:
  `current`, `stopped` or `ended`.
served_document: runs
served_heading: '`recording` — whether a session still records'
---

Never a yes or no: `current` when the latest *state frame* is younger than three of its cadences,
`stopped` when it is older and not the last one (the session hangs or its process died; the activity
list tells which), `ended` when the latest frame is the one written at the unit's end. Null before
the end of a session replaying recorded data and of a backtest's scenario, whose frames come at
replay speed. The run list carries the same verdict on every row that records state frames, and a
unit's recorded-streams timeline beside its streams. Not the staleness contract's `stale`, which
judges the session's INPUTS and travels inside the frame. See
[state frames](../../docs/consumer/state-frames.md).

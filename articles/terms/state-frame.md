---
id: state-frame
article_kind: term
title: state frame
qualifier: '`frame` on the state-frame route, `state_frames` in a unit''s recorded streams'
audience:
- algo
- code
- consumer
short_text: >-
  What a run held and decided at one moment: its account, its open positions and resting orders,
  every worker output and its decision.
served_document: state-frames
served_heading: 'The frame'
---

Kept in `io/state_frames.jsonl`; a session's profile sets it up under `state_frames`, and a backtest
that switches it on writes one file per scenario. Written on a cadence of the canonical clock, when
a bar closes, when the decision sends an order, and once at the end (#579). A session's are the live
side of a comparison with a backtest, which unlike the backtest cannot be run again; its latest
frame is served with its age while it runs (#611, see *recording*). Not the dashboard's *frame*,
which is built only while a display runs and keeps only the latest. See
[Live Telemetry](../../docs/architecture/live_telemetry_architecture.md#the-recorded-state-frame--not-this-stream).

---
id: cadence
article_kind: term
title: cadence
audience:
- algo
- code
short_text: >-
  How often something recurs; always said with WHAT recurs, because the word means different things
  in different places.
---

The *state frame*'s cadence is a setting: `state_frames.cadence_timeframe` in a profile (`M1` by
default), one frame per period of that timeframe on the *canonical clock*, served as
`cadence_timeframe` and `cadence_s`. A signal source's `cadence_seconds` is a measurement: the
median distance between its snapshots in the archive. How often a worker computes — on every tick or
once per closed bar — is served as its `compute_basis` (`live` · `bar_close`). See
[State frames](../../docs/consumer/state-frames.md).

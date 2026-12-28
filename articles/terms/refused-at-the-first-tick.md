---
id: refused-at-the-first-tick
article_kind: term
title: refused at the first tick
qualifier: '`refused_at_first_tick`'
audience:
- algo
- code
short_text: >-
  A live-adapter session that stopped at its first tick because its *warmup history* could not be
  completed there: the venue had not yet committed the period that ended since the boot read, or
  could not be read again.
---

A refusal of the SESSION, never of an order — no order is *denied* or *rejected* by it. Graded
`failed` like any emergency. The tick's workers and decision did not run, but a heartbeat pass
before it may have sent an order. Not a start refused before the loop — by the cold start or the
Field Study's preflight: that one is graded by what it logged, and its operator alert reads STARTUP
REFUSED. See [Warmup History](../../docs/architecture/warmup_history.md).

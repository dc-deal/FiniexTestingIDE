---
id: own-exit
article_kind: term
title: own exit · own level
qualifier: '`OwnExitLevels`, `close_position(..., exit=OwnExit(...))`'
audience:
- algo
- code
short_text: >-
  A stop or a target a decision logic keeps itself and checks on every tick, closing through its own
  `close_position` when the market reaches it — the exit on a venue whose API holds no level for a
  position, as Kraken's does not.
---

No order carries it and the position does not either: the trade keeps its `sl_triggered` /
`tp_triggered` reason and names the level that fired (its exit slippage is measured against it),
while `stop_loss` / `take_profit` on the position and the trade stay empty, and so do the R-multiple
and, where no trade has one, `expectancy`. Counted in `sl_tp_triggered` like a close the framework's
own level check made, once when the close goes out. See
[Quickstart — Own Exits](../../docs/user_guides/quickstart_guide.md).

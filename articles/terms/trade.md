---
id: trade
article_kind: term
title: trade
audience:
- algo
- code
- consumer
short_text: >-
  One close of a position, as the trade history records it: a full close books one, each partial
  close one more, so a trade is not its position.
served_document: runs
served_heading: 'What the run did'
---

Its key is the unit, the position and the tick it closed on (`scenario_name`, `position_id`,
`exit_tick_index`). The order history's `close` row and the trade are made in the same step; the row
does not carry the trade's tick yet.

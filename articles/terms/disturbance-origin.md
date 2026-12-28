---
id: disturbance-origin
article_kind: term
title: disturbance origin
qualifier: '`disturbance_origin`, `disturbance_origins`'
audience:
- algo
- code
short_text: >-
  Whether an outage a run saw in one of its data sources really happened (`live-real`) or was injected
  by a stress test (`stress-injected`).
---

Not what caused it. `live-real` is also what a backtest records for a hole in the archive it reads:
nobody injected it. See *origin* for who started a run and *data origin* for whose data it read.

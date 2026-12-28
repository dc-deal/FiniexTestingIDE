---
id: public-trade
article_kind: term
title: public trade
qualifier: '`public_trade_id`'
audience:
- algo
- code
short_text: >-
  One print of the venue's market, as its public trade channel reports it, numbered by the venue
  with ids rising per pair — not every id becomes a public trade (Kraken's `trade_id`; the tick
  archive's `trade_id` column, from collector format 1.7.0; the tick index's `trade_id_gaps`).
---

Not a *trade* (one close of our own position) and not the `trade_id` of one of OUR executions on an
order event or an execution row. A live session records the public trade ids around each outage of
its tick stream, never on a tick. See
[AutoTrader Data Intake](../../docs/autotrader/autotrader_data_intake.md).

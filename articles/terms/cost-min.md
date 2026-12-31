---
id: cost-min
article_kind: term
title: cost_min
qualifier: on a symbol's specification
audience:
- algo
- code
short_text: >-
  The smallest order VALUE a venue accepts, in the quote currency — Kraken's `costmin`; `0.0` where
  the venue declares none.
---

A second minimum beside `volume_min`, which counts lots — base units where `contract_size` is 1, as
on Kraken spot: an order has to meet both. Not a fee. See
[Broker Configuration](../../docs/broker_config_guide.md).

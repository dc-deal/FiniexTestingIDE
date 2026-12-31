---
id: server-clock
article_kind: term
title: server clock
qualifier: '`server_clock`'
audience:
- algo
- code
short_text: >-
  The clock a venue stamps its own data with, declared per broker in `market_config.json` as an IANA
  zone and the whole hours the server runs ahead of it.
---

The MT5 server is `America/New_York` + 7 — UTC+2 in US winter, UTC+3 in summer — so its times are
converted per tick by that rule, never by one fixed offset. Not the *canonical clock* and not a
collector machine's own clock. See
[Data Import Pipeline](../../docs/data_pipeline/data_import_pipeline.md).

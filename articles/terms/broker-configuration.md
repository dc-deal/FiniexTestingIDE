---
id: broker-configuration
article_kind: term
title: broker configuration
qualifier: '`broker_config_id`'
audience:
- algo
- code
short_text: >-
  The symbol specifications and fee structure a run trades with, assembled at its start: for a
  dynamic broker (`kraken_spot`) the runtime cache's specs and the seed's fees — in a live-adapter
  session with `auto_detect_fee_tier` on, the venue's fee tier replaces the seed's rates; for a
  static broker, and for a mock session, the seed file.
---

`config_hash` digests its symbol specifications and fee structure; every run, a session and a
backtest alike, freezes the content in the run-config store and names it as `broker_config_id` in
its broker section. See [Data Storage Layout](../../docs/architecture/data_storage_layout.md).

---
id: rendered-configuration
article_kind: term
title: rendered configuration
qualifier: '`rendered_config_id`'
audience:
- algo
- code
- consumer
short_text: >-
  What a run ran with, as opposed to the file it was given: its configuration with every default
  filled in and the application's own settings merged under it.
served_document: rendered-config
served_heading: 'Two documents of one shape'
---

For an AutoTrader session that is the profile with the `app_config.autotrader` layer merged in,
every parameter's schema default filled, and the broker's `market_config.json` entry; for a backtest
the same per scenario — the strategy with every default filled, the blocks the scenario ran with,
the broker's entry and the market rules of its market type — with every sweep combination rendering
its own. A strategy component given as a file is named the way the configuration names it, never by
the absolute path a machine resolved. Frozen in the run-config store at the run's start and named by
its header. A record of what ran, not a schema — a later algo version may drop a parameter and the
document stays true. See [Data Storage Layout](../../docs/architecture/data_storage_layout.md).

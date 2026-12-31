---
id: twin-pairing
article_kind: term
title: twin pairing
qualifier: '`deployment.tested_by` in an AutoTrader profile'
audience:
- algo
- code
- consumer
short_text: >-
  A deployment naming the backtest that tested its strategy, and the check at every start whether
  that backtest runs the strategy the session runs.
served_document: run-header
served_heading: 'Twin pairing — the backtest a session was held against'
---

The named scenario set is loaded and rendered, and its strategy part of the *composite key* held
against the session's — *same*, *different*, *not checked* or *not declared*. The value is a
scenario set's path, the recipe, not a run; after a sweep it names the confirmation backtest of the
chosen combination, never the sweep. `_by` here names a means, as in `detected_by`, not an actor as
in `attested_by`. It informs and never refuses a start. The run header records the result as
`twin_pairing`, written once at the start. See
[AutoTrader Configuration](../../docs/autotrader/autotrader_configuration.md).

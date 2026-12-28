---
id: dry-run
article_kind: term
title: dry run
audience:
- algo
- code
short_text: >-
  An AutoTrader session on a live adapter whose `dry_run` resolves true: real ticks, every order
  validated by the venue and never placed, fills simulated locally.
---

A mock session is not called a dry run, although the `dry_run` flag reads true for it too. To be
renamed *paper* (#304). See
[AutoTrader Configuration](../../docs/autotrader/autotrader_configuration.md).

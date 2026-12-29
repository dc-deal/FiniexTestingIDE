---
id: dry-run
article_kind: term
title: dry run
audience:
- algo
- code
- consumer
short_text: >-
  An AutoTrader session on a venue's live feed that places no order: the venue validates each one,
  and its fill is simulated.
served_document: run-kinds
served_heading: 'The kinds of run by name'
---

A session on a live adapter whose `dry_run` resolves true. A mock session is not called a dry run,
although the `dry_run` flag reads true for it too. To be renamed *paper* (#304). See
[AutoTrader Configuration](../../docs/autotrader/autotrader_configuration.md).

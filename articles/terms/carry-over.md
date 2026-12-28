---
id: carry-over
article_kind: term
title: carry-over
audience:
- algo
- code
short_text: >-
  What one session hands the next session of the same bot: the algo's memory, and the framework's
  record of keys, positions, the risk baseline and the drawdown curve.
---

Keyed by the bot, overwritten, and never kept per run. A document written under another profile name
is not this bot's, except for a *declared continuation*. The baseline and the curve follow the kind
of run: a rehearsal's never reach real money. See
[Data Storage Layout](../../docs/architecture/data_storage_layout.md).

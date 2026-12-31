---
id: strategy-files
article_kind: term
title: strategy files
qualifier: '`strategy_files/` in a run directory'
audience:
- algo
- code
short_text: >-
  The files a strategy keeps with its run through `self.strategy_file(name)`: written at once,
  replaced whole, never read or served by the framework, one folder per scenario in a backtest.
---

Not the *strategy* configuration a run records, and not its diagnostics tables. See
[Store Entry Members](../../docs/architecture/store_entry_members.md#strategy-files).

---
id: footprint
article_kind: term
title: footprint
qualifier: '`footprint.json` in a run directory'
audience:
- algo
- code
short_text: >-
  A run's own record of what it wrote, written as its very last step: every file it held, with its
  size, and for each file written only sometimes whether this run expected it and why.
---

A run with one is *closed*. Not the folder's listing, which anyone can take; the footprint is what
the run itself said. `store_cli.py run-footprint` reads a run against it. See
[Store Entry Members](../../docs/architecture/store_entry_members.md#the-footprint-a-run-closes-with).

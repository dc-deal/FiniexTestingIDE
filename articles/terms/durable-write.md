---
id: durable-write
article_kind: term
title: durable write
audience:
- algo
- code
short_text: >-
  A file written so that a crash of the MACHINE cannot leave it empty: its bytes forced to the disk
  before it is renamed over its target, and the rename after it.
---

Every write is atomic — a crash of the process leaves the old file or the new one — but only a store
whose kind needs it writes durably: a record, a carry-over, an archive, and the SPECIAL stores that
say so. See [Data Storage Layout](../../docs/architecture/data_storage_layout.md), *Five kinds*.

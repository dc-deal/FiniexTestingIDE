---
id: file-identity
article_kind: term
title: file identity
qualifier: 'tick index: `file_size_bytes`, `file_mtime_ns`'
audience:
- algo
- code
short_text: >-
  A tick file's size and modification time as the tick index records them.
---

An index update keeps the entry of a file whose size and time are unchanged and reads every other
file again; an index that records none is rebuilt in full once. Not the *code identity* of a run,
and not an `IDENTITY` column of the ledger.

---
id: entry-member
article_kind: term
title: entry member
audience:
- algo
- code
short_text: >-
  One file a store entry may hold, declared by the store: its path, its shape (a *snapshot member*,
  a stream, a report output, a log), which pipeline writes it and when, and which column of the run
  index lists it.
---

A run's directory and a sweep's are declared this way, and the writers build their paths from the
same names. Never *member* alone — an archive's members and an enum's are other things. See
[Store Entry Members](../../docs/architecture/store_entry_members.md).

---
id: next-from
article_kind: term
title: next_from
qualifier: on a unit's recorded-streams window
audience:
- algo
- code
short_text: >-
  Where the records a page left out begin: the start of the millisecond the first of them falls in,
  set only when the page left some out (`truncated`).
---

The next page is asked from it; a page never ends inside a millisecond, so no record is repeated or
skipped. See [recorded streams](../../docs/consumer/recorded-streams.md).

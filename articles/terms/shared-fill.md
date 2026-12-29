---
id: shared-fill
article_kind: term
title: shared fill
qualifier: '`shared_by`'
audience:
- algo
- code
- consumer
short_text: >-
  An execution that several trade rows of one unit carry: a partial close copies the position's
  entry fills onto every record it produces.
served_document: trade-history
served_heading: 'The fills behind a row'
---

`shared_by` counts them per unit, because two scenarios on one symbol mint the same synthetic ids.

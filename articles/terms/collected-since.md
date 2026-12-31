---
id: collected-since
article_kind: term
title: collected since
qualifier: '`collected_since` on a symbol''s coverage'
audience:
- algo
- code
- consumer
short_text: >-
  The instant our own collection takes over from a venue's published history for that symbol.
served_document: market-data
served_heading: 'The walk, from venue to bars'
---

That is the *seam*, as the bar files record it. A bar opening before it was rendered from the
venue's record, not ours; `null` where the symbol's bars hold no external history before collected
data. See [Market data](../../docs/consumer/market-data.md).

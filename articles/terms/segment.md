---
id: segment
article_kind: term
title: segment
audience:
- algo
- code
short_text: >-
  In the drawing channel (#379), a price held from one time to another: `from`, `to`, `price`.
---

A span of time with no price is not a segment. Until contract 12 the API served a booking period's
fields as `segment_*`; they are `period_*` since, and parts of the code still call a period a
segment. Not a *route segment*, one part of a URL path, such as `trade-history` in
`/api/v1/docs/trade-history`.

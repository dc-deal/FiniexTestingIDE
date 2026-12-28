---
id: resolved
article_kind: term
title: resolved · unresolved
audience:
- algo
- code
short_text: >-
  Two meanings, told apart by where they stand.
---

On an order event, `unresolved` is a request whose answer was lost or named nothing, and `resolved`
the asking that settled it — the request is in `lost_request`. On a broker answer, `UNRESOLVED`
means the request got no usable answer — the venue could not be reached, its answer could not be
read, or the request worker crashed on the job — so the answer says nothing about the order, which
the venue may hold.

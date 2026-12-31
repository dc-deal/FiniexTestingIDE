---
id: algo-mask
article_kind: term
title: algo mask
qualifier: '`AlgoPosition`, …'
audience:
- algo
- code
short_text: >-
  What an algo receives in place of an engine object: a read-only view that shows a declared set of
  fields and computes what moves with the market when it is read.
---

The decision trading API hands out masks, never the engine's own objects, so a field the engine
gains reaches no algo until a mask declares it (#653). Not a pandas boolean mask. See
[Algo Masks](../../docs/user_guides/algo_masks.md).

---
id: loop-core
article_kind: term
title: loop core
audience:
- algo
- code
short_text: >-
  The part of both pipelines that decides what happens in which order: the event model and its one
  timeline, and the dispatcher that owns the order of a pass.
---

The two *event loops* are its drives: each takes the instants of its pipeline's timeline and hands
every one to the dispatcher. Not the *event loop* itself, which is a pipeline's drive. See
[The Loop Core](../../docs/architecture/loop_core_architecture.md).

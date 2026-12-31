---
id: checkpoint
article_kind: term
title: checkpoint
qualifier: of a behaviour comparison
audience:
- algo
- code
short_text: >-
  What a comparison of two code stands leaves behind for a deployment: its result, and what the new
  stand computed on which inputs, so a deploy nobody compared reads as not checked and the next
  comparison need not run that stand again.
---

Kept by `compare --profile`, looked up by `check`. No run and no carry-over: a session continues from
its cold-start state, never from a checkpoint. See
[Comparing Two Code Stands Before a Deploy](../../docs/user_guides/behaviour_comparison_guide.md).

---
id: behaviour-comparison
article_kind: term
title: behaviour comparison
qualifier: '`behaviour_comparison_cli.py compare`'
audience:
- algo
- code
short_text: >-
  One fixed backtest run on two code stands — the code that runs now and the code that is to be
  deployed, a framework commit and a strategy commit each — from throwaway trees against scratch
  data homes, to see whether what a strategy does changed, not only its code.
---

Not the *code stand* comparison of a deployment's sessions, which says where the code moved and not
whether it mattered, and not the divergence report's A/A, which holds a deployment's own window on
its release and on this tree. Its result names each kind of record `IDENTICAL` or `DIFFERENT`, as
the A/A does, or *unstable*, *reshaped* or *unseen*. See
[Comparing Two Code Stands Before a Deploy](../../docs/user_guides/behaviour_comparison_guide.md).

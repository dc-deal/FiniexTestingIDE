---
id: a-a
article_kind: term
title: A/A
qualifier: '`divergence_report_cli.py aa`'
audience:
- algo
- code
short_text: >-
  One window backtested twice with the same inputs, on the release a deployment's sessions ran and
  on the current tree, and the two compared event by event (#512).
---

Replay is deterministic, so they must be identical; a difference means the instrument changed, not
the market. See [CLI Tools Guide](../../docs/cli_tools_guide.md).

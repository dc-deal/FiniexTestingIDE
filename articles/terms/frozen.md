---
id: frozen
article_kind: term
title: frozen
audience:
- algo
- code
short_text: >-
  Kept by a run, at its start, as a copy in the run-config store and named by its content: the
  configuration it was given (`config_id`), the one an AutoTrader session ran with
  (`rendered_config_id`), the broker configuration (`broker_config_id`).
---

A frozen copy is never rewritten, so an old run keeps saying what it used. Not the fee seed's
`_fee_structure_frozen`, which records when a declared fee rate was set, and not a *golden sample*'s
freeze, which copies a fixture production into the code tree. See
[Introduction](../../docs/introduction_to_the_ide.md).

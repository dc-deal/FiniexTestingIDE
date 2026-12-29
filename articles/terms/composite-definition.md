---
id: composite-definition
article_kind: term
title: composite definition
qualifier: '`composite_definition_id` on a run''s header'
audience:
- algo
- code
- consumer
short_text: >-
  Which settings must agree before two accounts' results add up to one *composite*, one section per
  kind of document: a backtest's scenario and a session's profile.
served_document: run-header
served_heading: 'What the header holds'
---

Kept in `configs/composite_definition.json`. Each setting is `defining` (part of the *composite
key*), `neutral` (not part of it), or `excluding` (the account is left out while it is switched on);
a few settings are the floor, which always splits and which no definition can loosen. A run
*freezes* the definition it starts under and its header names the copy, so editing the file changes
the next run and never a recorded one. See [The run header](../../docs/consumer/run-header.md).

---
id: fingerprint
article_kind: term
title: fingerprint
audience:
- algo
- code
short_text: >-
  A hash over content: two equal fingerprints mean equal content.
---

Which content matters. `composite_definition_fingerprint` on a run's header covers the one section
of the *composite definition* that applies to the run's kind — two runs whose fingerprints agree
group their results by the same rules. It is not the *composite definition*'s id
(`composite_definition_id`), which names the frozen copy of the whole definition and moves when any
section of it changes. The ids a run names — `config_id`, `rendered_config_id`,
`composite_definition_id`, `broker_config_id` — are fingerprints of a whole document too, and are
called ids because a frozen copy can be read back by them.

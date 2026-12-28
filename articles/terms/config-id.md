---
id: config-id
article_kind: term
title: config id
qualifier: '`config_id`'
audience:
- algo
- code
short_text: >-
  The content id of the configuration a run was GIVEN: the scenario set or profile as written,
  *frozen* when the run started.
---

Not what it ran with — an AutoTrader session's configuration with every default filled is
`rendered_config_id`, and a sweep's combinations all name the base set; what each changed is on its
ledger row (`param_hash`, `strategy_config_json`).

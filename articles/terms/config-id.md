---
id: config-id
article_kind: term
title: config id
audience:
- algo
- code
- consumer
field_key: config_id
---

That is the scenario set or profile as written, *frozen* when the run started, not what it ran with
— an AutoTrader session's configuration with every default filled is `rendered_config_id`, and a
sweep's combinations all name the base set; what each changed is on its ledger row (`param_hash`,
`strategy_config_json`).

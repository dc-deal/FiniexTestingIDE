---
id: variant
article_kind: term
title: variant
qualifier: '`base_scenario_set`, `variant_kind`'
audience:
- algo
- code
- consumer
short_text: >-
  A configuration file that names a scenario set as its base and changes only the sections its kind
  allows; everything else is read from the base.
served_document: config
served_heading: 'A stress variant is served with its base'
---

A *sweep* spec is one kind and changes `strategy_config`; a **stress variant** lays a
`stress_test_config` over every scenario of its base and runs as one backtest named by the variant
file. Its run's source is the variant and the base together — the base embedded under
`base_scenario_set_content` — so its `config_id` names the pair. A variant's base is always a
scenario set, never another variant. The configuration directory lists a stress variant as a row of its
own, with its base's scenarios, and no sweep. Not a *combination*, which is one of a sweep's runs. See
[Configuration Cascade](../../docs/config_cascade_guide.md#-variants--a-file-derived-from-a-scenario-set).

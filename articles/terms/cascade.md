---
id: cascade
article_kind: term
title: cascade
audience:
- algo
- code
short_text: >-
  How a configuration value is layered: the *configuration layers* a pipeline's merge steps lay over
  one another.
---

For a scenario: application defaults, then the set's `global` block, then the scenario. For an
AutoTrader profile: `app_config.autotrader` defaults under the profile. The workspace copy of a
shipped file is a configuration layer too, but the file's reader lays it before the cascade starts;
no cascade step does. See [Config Cascade](../../docs/config_cascade_guide.md).

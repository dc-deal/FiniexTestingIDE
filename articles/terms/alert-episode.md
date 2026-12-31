---
id: alert-episode
article_kind: term
title: alert episode
audience:
- algo
- code
short_text: >-
  One symptom as the operator hears it: an *operator alert* when it starts, the all-clear once it
  has stayed away for `all_clear_after_s`, and a recurrence before the all-clear inside the same
  episode — so a breaker or a feed flapping around its threshold is two messages, not one per
  crossing.
---

Not the *disturbance episode* a run report counts (`disturbance_episode_count`), one per stale
stretch of an input: one alert episode can span several of them. See
[Unattended Operation](../../docs/autotrader/unattended_operation.md) and, for the disturbance
episode, [Outage Handling](../../docs/user_guides/outage_handling_guide.md).

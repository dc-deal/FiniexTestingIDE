---
id: operator-alert
article_kind: term
title: operator alert
audience:
- algo
- code
short_text: >-
  A message an AutoTrader session sends its operator out of band, over Telegram: a start that failed
  or was refused, an abort, an emergency stop, the breaker, stale inputs, a stalled loop, the
  session's end.
---

Always *operator* alert — `AwarenessLevel.ALERT` is a display severity, `alert_only` a
reconciliation mode, and `on_give_up: alert` a connection's give-up rule (log an error and go on —
for the alert channel's own ladder, the one message is dropped); none of them sends anything. A
symptom is one *alert episode*. See
[Unattended Operation](../../docs/autotrader/unattended_operation.md).

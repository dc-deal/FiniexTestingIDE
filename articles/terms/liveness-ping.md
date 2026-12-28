---
id: liveness-ping
article_kind: term
title: liveness ping
audience:
- algo
- code
short_text: >-
  The ping an AutoTrader session sends a monitoring service every interval while its event loop is
  still passing; the monitor raises the alarm when pings stop.
---

It vouches for the LOOP, not the process, so a hung session goes silent too — and for one bot: each
bot pings a check of its own. Not the *heartbeat*: that is the tick loop's idle pass when no tick
arrives. See [Unattended Operation](../../docs/autotrader/unattended_operation.md).

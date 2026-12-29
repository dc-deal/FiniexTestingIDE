---
id: mock-session
article_kind: term
title: mock session
audience:
- algo
- code
- consumer
short_text: >-
  An AutoTrader session that replays archived ticks against a simulated broker: it places nothing,
  and is reported like every AutoTrader session.
served_document: run-kinds
served_heading: 'The kinds of run by name'
---

Its profile declares `adapter_type: mock`, and the `scenario_settings` window goes from the archive
through the whole AutoTrader stack against the `MockBrokerAdapter`. See
[Mock Adapter](../../docs/architecture/mock_adapter_guide.md).

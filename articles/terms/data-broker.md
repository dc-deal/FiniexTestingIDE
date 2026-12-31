---
id: data-broker
article_kind: term
title: data broker
qualifier: '`data_broker_type`'
audience:
- algo
- code
- consumer
short_text: >-
  The broker whose tick archive a scenario or a mock session reads, and the key the bar routes are
  addressed by.
served_document: scenario-details
served_heading: 'Which data the scenario read'
---

A backtest simulates its orders against the same broker's configuration; a mock session may trade
against another one (`broker_type`); a venue session reads its own broker's feed. In a report it is
each unit's `data_broker_type`; in the configuration directory, a row's `data_broker_types`.

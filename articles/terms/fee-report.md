---
id: fee-report
article_kind: term
title: fee report
qualifier: '`fee_report`'
audience:
- algo
- code
- consumer
short_text: >-
  Where a venue reports the fee it charged for a fill, as its adapter declares it: `status_answer` —
  in the answer that reports the order filled, as Kraken does; `executions` — only with the order's
  executions, after the fill; `not_reported` — no fee per fill, as at a spread broker.
served_document: broker
served_heading: 'Whose figure a fill''s fee is'
---

A declaration, not a report of fees: it decides whether a live fill can carry the venue's own figure
(*fee source*). The broker section serves it for every run, beside `venue_fee_expected` — whether
the run's fills carry the venue's own fee — and a field study's capture records it in its header.
See [Broker Trade Records](../../docs/architecture/broker_trade_records.md).

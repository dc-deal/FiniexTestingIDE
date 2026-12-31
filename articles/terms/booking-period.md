---
id: booking-period
article_kind: term
title: booking period
audience:
- algo
- code
- consumer
short_text: >-
  One sealed period of one run unit, bounded by the market's trading day and numbered from 1; the
  ledger holds one row per booking period, in its account's currency.
served_document: booking-periods
served_heading: 'Which days have a row, and where a day ends'
code: python/framework/types/run_results_types.py::BookingPeriod
---

Every trading day of the market calendar has one, a day without a tick included (`tick_count` 0). In
code `BookingPeriod` and `period_no`. See
[Accounting Periods](../../docs/architecture/accounting_periods.md).

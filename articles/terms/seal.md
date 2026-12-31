---
id: seal
article_kind: term
title: seal
qualifier: of a trading day
audience:
- algo
- code
short_text: >-
  The close of a booking period at its trading day's boundary: stamped with the boundary instant,
  whichever event noticed it, and read as the account stood before that event.
---

A session books each sealed day into the ledger at once, and in the same step moves its streams'
lines of that day into *day records*; the log lines say `Booking period 001 sealed` and
`Day records sealed for …`. See
[Accounting Periods](../../docs/architecture/accounting_periods.md#where-a-trading-day-ends).

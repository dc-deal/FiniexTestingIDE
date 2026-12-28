---
id: booking-state
article_kind: term
title: booking state
qualifier: '`booking_state`'
audience:
- algo
- code
code: python/framework/types/api/report_types.py::SessionBookingState
short_text: >-
  Whether a deployment's session has booked figures, and if not, why: `booked`; `failed`, the run
  failed before it measured anything, so its ledger row holds no figure; `not_booked_yet`, its first
  booking period has not closed.
---

Not the state of a booking period. In code `SessionBookingState`. See the served document on
deployments (`docs/consumer/deployments.md`).

---
id: boot-read
article_kind: term
title: boot read
audience:
- algo
- code
short_text: >-
  What an AutoTrader start reads of the venue's closed orders since its carry-over was last written:
  which orders of its own the venue finished while no session was there, each filed against the book
  the carry-over holds — *accounted for*, an unbooked entry or close, or unclear — and a market
  order of its own still working at the venue is filed *in flight*.
---

A buy it can prove — whole, priced, with no doubt beside it — the start books as the position the
stopped session would have written (`booked_position_id` on the cold-start record's fill: a position
the start booked, not *booking state*, which says whether a deployment's session has booked
figures), and a market buy of its own in flight with nothing executed it *adopts* and follows
(`adopted_order_id`). Any other fill the book does not hold, an order in flight, or a read that
could not finish, holds the session's entries (`unbooked_fill`). Not a *reconciliation*, which runs
during a session; the boot read runs once, before the first order. See
[When the Venue's Account and the Bot's Book Disagree](../../docs/autotrader/venue_account_divergence.md).

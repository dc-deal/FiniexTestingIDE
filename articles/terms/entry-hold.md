---
id: entry-hold
article_kind: term
title: entry hold
qualifier: '`entries_held` as a rejection and an end reason'
audience:
- algo
- code
- consumer
short_text: >-
  A session that runs and opens nothing new: it manages and closes its position, and every order
  that would open one is refused at the order path.
served_document: order-history
served_heading: 'Rejections'
---

Its alerts are headed Entries held and Entries lifted. A start holds its entries when orders of
another owner rest on the bot's own instrument while the account is declared exclusive; a running
session holds them while its money record — the order events and the trades — cannot be written
(`record_unwritable`), until the lines it kept in memory are on the disk; and a start holds them
when its *boot read* finds a fill of its own the book does not hold, or cannot finish
(`unbooked_fill`), until an operator lifts it at a start they watch — or, where it holds over market
buys the start adopted in flight and nothing else, until each has ended with an outcome the venue
reported. A hold is *lifted* — by its cause measurably gone, or by the operator — and never by time.
*Hold* here is the verb of withholding: not a *holding*, which is a spot balance, and lifting a hold
is not a *release* of the software. See
[Capital and Safety](../../docs/autotrader/autotrader_capital_and_safety.md).

---
id: broker-ref
article_kind: term
title: broker ref
qualifier: '`broker_ref`'
audience:
- algo
- code
short_text: >-
  The venue's handle for an order — a txid at Kraken, a ticket at MT5 — under one name above the
  adapter.
---

Known once the venue has answered; an amend that replaces it is recorded as `modified` with the old
handle in `previous_broker_ref`. Not the *client order id*, which is ours.

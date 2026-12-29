---
id: broker-ref
article_kind: term
title: broker ref
qualifier: '`broker_ref`'
audience:
- algo
- code
- consumer
short_text: >-
  The venue's own handle for an order, such as a transaction id at Kraken or a ticket at MT5.
served_document: order-events
served_heading: 'One event, field by field'
---

One name for all of them above the *adapter*. Known once the venue has answered; an amend that
replaces it is recorded as `modified` with the old handle in `previous_broker_ref`. Not the *client
order id*, which is ours.

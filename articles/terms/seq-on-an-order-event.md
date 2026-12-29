---
id: seq-on-an-order-event
article_kind: term
title: seq · submitted_seq
qualifier: on an order event
audience:
- algo
- code
- consumer
short_text: >-
  `seq` numbers a run unit's order events and IS the order of the stream; never sort by time
  instead, because several steps often carry the same instant.
served_document: order-events
served_heading: '`submitted_seq` ties the steps of one order together'
---

`submitted_seq` is the `seq` of the submission an event belongs to — of the adoption, for an adopted
order — and is how the steps of one order are grouped, since the *order id* repeats across a
position's orders.

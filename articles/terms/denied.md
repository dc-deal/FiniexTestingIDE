---
id: denied
article_kind: term
title: denied
qualifier: an order status and an order event
audience:
- algo
- code
- consumer
short_text: >-
  Refused HERE, before anything was sent: a lot size the venue would not take, funds already
  committed, the order guard.
served_document: order-events
served_heading: 'What happened — `event_type`'
---

Never submitted, so a denied order event carries no `submitted_seq`. A refusal the venue made is
*rejected*.

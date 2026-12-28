---
id: client-order-id
article_kind: term
title: client order id
qualifier: '`client_order_id`'
audience:
- algo
- code
short_text: >-
  Our key for an order, sent with it on the wire so the venue's answers and its list of open orders
  can be matched back to us — and to this session, whose run id it carries a piece of, beside a
  counter.
---

Live only; a backtest sends none. Not the *order id* (`pos_btcusd_47`), which never goes on the
wire, and not the *broker ref*, which is the venue's.

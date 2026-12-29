---
id: closed-externally
article_kind: term
title: closed externally
qualifier: '`close_reason: closed_externally`; `external_closes`; `origin.book_closed_externally`'
audience:
- algo
- code
- consumer
short_text: >-
  A spot position whose holding an operator sold outside the bot, by hand at the venue, booked as
  closed when a start was told so (`--book-closed-externally`) and the venue's balances confirmed
  the coins were gone.
served_document: run-header
served_heading: 'Origin — who started the run'
---

Booked at the entry price with *exit observed* false, and without moving a balance, because the
venue already shows the sale. Not *external*, which is the origin of archived data.

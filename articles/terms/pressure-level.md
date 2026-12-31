---
id: pressure-level
article_kind: term
title: pressure level
qualifier: '`pressure_level`'
audience:
- algo
- code
- consumer
short_text: >-
  How close the machine's memory is to the limit that binds it: `ok`, `warn` from one threshold,
  `critical` from the next.
served_document: server
served_heading: '`/machine-resources` — how full the machine is'
---

Memory alone is graded — a busy processor is the machine doing its work, while memory that runs out
is the moment the operating system ends a process. Not a log level, and not the machine's *host*
identity (see [Asking the server about itself](../../docs/consumer/server.md)).

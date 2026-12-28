---
id: host-id
article_kind: term
title: host id
qualifier: '`host_id` on `/health`, `origin_host` on a row'
audience:
- algo
- code
short_text: >-
  Which installation an answer or a row comes from: an identity minted once per installation and
  kept in its data home, so it stays across a restart, a redeploy and a new address.
---

Neither a machine's name nor its address. `host_name`, beside it on `/health`, is a name for people
to read, from the installation's configuration, and never a key.

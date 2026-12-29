---
id: host-id
article_kind: term
title: host id
qualifier: '`host_id` on `/health`, `origin_host` on a row'
audience:
- algo
- code
- consumer
short_text: >-
  Which installation an answer or a row comes from: an identity minted once per installation, so it
  stays across a restart, an update and a new address.
served_document: run-header
served_heading: 'Origin — who started the run'
---

It is kept in the installation's *data home*, which a redeploy leaves alone. Neither a machine's
name nor its address. `host_name`, beside it on `/health`, is a name for people to read, from the
installation's configuration, and never a key.

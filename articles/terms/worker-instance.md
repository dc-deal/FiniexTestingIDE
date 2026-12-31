---
id: worker-instance
article_kind: term
title: worker instance
audience:
- algo
- code
- consumer
short_text: >-
  One named use of a worker in a strategy, with parameters of its own.
served_document: worker-decision
served_heading: 'What a strategy is made of'
---

`worker_instances` maps the instance name (`rsi_fast`) to its type string (`CORE/rsi`), and the
instance's parameters sit under `workers.<instance name>`. One strategy may use the same worker type
twice under two names. See [Worker Naming](../../docs/user_guides/worker_naming_doc.md).

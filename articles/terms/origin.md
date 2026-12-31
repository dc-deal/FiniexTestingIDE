---
id: origin
article_kind: term
title: origin
qualifier: '`origin`'
audience:
- algo
- code
- consumer
short_text: >-
  Who started a run or an activity: how (`cli`, `sweep`, `direct`, `api`), which client, for which
  account and on which installation — the block every run header records at its start, served on the
  run list and the activity list as `origin_channel`, `origin_client`, `origin_principal` and
  `origin_host`.
served_document: run-header
served_heading: 'Origin — who started the run'
---

The word alone keeps this one meaning. Whose recording a run's data is, is its *data origin*; whether
an outage was real or injected is its *disturbance origin*; in which place a configuration file lives is
its `config_origin`. See
[Run Origin & Code Identity](../../docs/architecture/run_origin_and_code_identity.md).

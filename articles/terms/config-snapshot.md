---
id: config-snapshot
article_kind: term
title: config snapshot
audience:
- algo
- code
- consumer
short_text: >-
  The FILE NAME of the configuration a run started from, recorded in its header (`config_snapshot`).
served_document: runs
served_heading: 'What the run was'
---

The *configuration name* says which file it was. The full strategy configuration a ledger row
carries is a different field, `strategy_config_json`; the copy served at
`/reports/runs/{run_id}/config` is the *frozen* configuration the run was given (`config_id`). See
[Data Storage Layout](../../docs/architecture/data_storage_layout.md).

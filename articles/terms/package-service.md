---
id: package-service
article_kind: term
title: package service
qualifier: '`package_service`; `packages` in a peer''s config file'
audience:
- algo
- code
short_text: >-
  A peer that serves its files as packages the import fetches with `--fetch`: the data collector
  (tick packages) and the RAG engine (signal packages).
---

Each is declared in its own peer's file with an `enabled` switch, off until a workspace copy turns
it on; `data_index_cli.py package-sources` lists them. Not the *service* account kind of the API.
See
[Data Import Pipeline](../../docs/data_pipeline/data_import_pipeline.md#fetching-from-the-package-services).

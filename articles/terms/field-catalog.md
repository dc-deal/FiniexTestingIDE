---
id: field-catalog
article_kind: term
title: field catalog
qualifier: '`GET /api/v1/fields`'
audience:
- algo
- code
- consumer
short_text: >-
  What the API says about its own fields, one row per served key: the label a screen shows, the
  sentence for a tooltip, the words for each value and what null means.
served_document: fields
served_heading: 'One row'
code: python/api/field_catalog/field_catalog.py::build_field_catalog
---

A key has one label in every response that serves it, and the label is the display term, never a
suggestion. Not the fixture catalog, which lists the runs a test client reads. See
[API Server](../../docs/architecture/api_server_architecture.md).

---
id: data-origin
article_kind: term
title: data origin
qualifier: '`data_origin_class`, `data_origin_classes`'
audience:
- algo
- code
- consumer
short_text: >-
  Whose recording archived data is: `production` or `development` for a collector of our own,
  `external` for a venue's published history, `unknown` where nobody has said.
served_document: gaps
served_heading: 'Whose silence it is'
---

Its *evidence grade* says how well that is known. Stamped at import as `origin_class`, carried into
every run's consumption record, and served as `data_origin_class` on a gap and `data_origin_classes`
on what a run read. Not the *broker*, and not whether a signal was real or generated: that is the
signal row's `data_nature`. See [Data Provenance](../../docs/architecture/data_provenance.md).

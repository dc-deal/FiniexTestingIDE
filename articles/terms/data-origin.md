---
id: data-origin
article_kind: term
title: data origin
qualifier: '`data_origin_class`, `data_origin_classes`'
audience:
- algo
- code
short_text: >-
  Which kind of source produced an archived file: `production`, `development`, `unknown` or
  `external`, with its *evidence grade* — stamped at import as `origin_class`, carried into every
  run's consumption record, and served as `data_origin_class` on a gap and `data_origin_classes` on
  what a run read.
---

Not the *broker*, and not whether a signal was real or generated: that is the signal row's
`data_nature`. See [Data Provenance](../../docs/architecture/data_provenance.md).

---
id: data-window
article_kind: term
title: data window
audience:
- algo
- code
- consumer
short_text: >-
  The market window one run unit was declared to cover (`data_windows` on the run header): a start,
  and an end unless it is open.
served_document: run-kinds
served_heading: 'Data windows are declared, not measured'
---

Not a span over several units. On this side a *window* is always a span of TIME — the served
`window_start`, `window_end`, `window_count` and `windows` mean the same — never a docked panel:
that is the FiniexViewer's *panel*, defined in its own glossary.

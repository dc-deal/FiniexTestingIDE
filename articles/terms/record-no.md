---
id: record-no
article_kind: term
title: record_no
qualifier: on every record of a unit's recorded-streams window
audience:
- algo
- code
- consumer
short_text: >-
  A record's position in its unit's stream, counted from 1 over the sealed trading days in order and
  then the running file.
served_document: recorded-streams
served_heading: 'The window'
---

It identifies the record in every answer — two state frames may share an instant — keeps its value
when its day is sealed, and the newest one equals the timeline's `record_count`. Derived when read,
not written into the record.

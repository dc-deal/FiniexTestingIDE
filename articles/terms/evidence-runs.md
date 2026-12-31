---
id: evidence-runs
article_kind: term
title: evidence runs
qualifier: '`evidence_runs` on a study certificate'
audience:
- algo
- code
short_text: >-
  The runs a release certificate rests on, each with its run id, the commit its code came from and
  its start.
---

A declared release fails when it is generated on another commit than theirs, and its `valid_until`
counts from the first one's start. Not the *evidence grade* of a run's data. See
[Field Study](../../docs/tests/live_field_study/field_study_guide.md#certificate).

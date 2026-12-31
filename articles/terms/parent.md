---
id: parent
article_kind: term
title: parent
qualifier: '`parent_id`, `parent_kind` on a run'
audience:
- algo
- code
- consumer
short_text: >-
  The sweep or the deployment a run belongs to: `parent_id` names it, `parent_kind` says which of the
  two it is.
served_document: run-kinds
served_heading: '`parent_id` and `parent_kind`'
---

A *combination* names its sweep, a session of a continuous bot its deployment, and a run that stands
alone names none. Neither parent is a run itself. The kind is recorded because the ids look alike. An
*activity* has a parent of another kind, the activity it runs inside (`parent_activity_id`). See
[Run Kinds](../../docs/consumer/run-kinds.md#parent_id-and-parent_kind).

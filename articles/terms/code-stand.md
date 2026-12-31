---
id: code-stand
article_kind: term
title: code stand
qualifier: '`code_stand` on a session''s ledger row, `code_stands` on a deployment'
audience:
- algo
- code
- consumer
short_text: >-
  Which code a session started on, per repository: the commit, any uncommitted changes on it, the
  commit's message and the commits before it.
served_document: deployments
served_heading: 'Which code the sessions started on'
---

The ledger's short form of the run header's code identity. Two sessions stand on the same code when
every repository shows the same commit and the same uncommitted changes; a commit nobody could read
is a stand of its own. The deployment view compares each session's with the previous session's. See
[Deployment Ledger](../../docs/user_guides/deployment_ledger_guide.md#a-code-change-draws-one-row-per-repository-and-one-dated-warning).

---
id: report-contract
article_kind: term
title: report contract
qualifier: '`report_contract`'
audience:
- algo
- code
short_text: >-
  The API contract version a run's reports were written under, stamped at its start.
---

Compared with the contract the server answers with, it tells an old run from a wrong one: a figure a
later contract added reads `0` or `null` on an older run. See
[Contract Log](../../docs/consumer/contract-log.md).

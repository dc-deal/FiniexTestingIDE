---
id: evidence-grade
article_kind: term
title: evidence grade
qualifier: '`origin_evidence`; `data_origin_evidence_grades` on a run'
audience:
- algo
- code
short_text: >-
  How well an archived file's *data origin* is known: `stamped` (its producer wrote its identity
  into the file), `attested` (an *attestation* covers it) or `unknown` (nobody has said anything).
---

Not how good the data is. Its `unknown` is not the origin class `unknown`, which means no producer
could be named, and a grade is not the *evidence runs* of a certificate. A run counts its files
without a stamp in `unstamped_input_files`. See
[Data Provenance](../../docs/architecture/data_provenance.md).

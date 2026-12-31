---
id: tick-package
article_kind: term
title: tick package
audience:
- algo
- code
short_text: >-
  One weekly delivery of the data collector's finished tick files: a zip per collector with a
  manifest naming every file and its SHA-256, sealed at a UTC cutoff (#120).
---

The import fetches it, imports it like any zip and acknowledges it with the zip's hash. Not a Python
package, and not the *data package* a user downloads to run the IDE out of the box (#564). The RAG
engine's signal packages follow the same contract; both come from a *package service*. See
[Data Import Pipeline](../../docs/data_pipeline/data_import_pipeline.md#fetching-from-the-package-services).

---
id: configuration-conflict
article_kind: term
title: configuration conflict
qualifier: '`config_conflicts`'
audience:
- algo
- consumer
- code
short_text: >-
  Something in a configuration file that no run accepts and that the files show without being loaded,
  such as a misspelt key or a variant's missing base.
served_document: directory
served_heading: 'What a run would refuse'
---

The configuration directory lists it on the file's row, which stays `readable`. A file without one is not
promised to start: a missing field or a value of the wrong type shows only when it is loaded. Not two files
of one name, which are two rows. See
[Configuration Cascade](../../docs/config_cascade_guide.md#-what-a-file-shows-before-a-run).

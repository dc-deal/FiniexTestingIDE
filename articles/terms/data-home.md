---
id: data-home
article_kind: term
title: data home
qualifier: '`FINIEX_DATA_HOME`'
audience:
- algo
- code
short_text: >-
  The directory the operator's state lives in, apart from the code: the workspace (`user_configs/`),
  the strategy directories and every store root resolve under it, so a deploy into a new code tree
  finds them again.
---

Unset, it is the working directory. Not the operating system's home directory (`~`), where the list
of what runs on the machine lives. See
[Data Storage Layout](../../docs/architecture/data_storage_layout.md).

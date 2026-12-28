---
id: configuration-name
article_kind: term
title: configuration name
qualifier: '`configuration_name`'
audience:
- algo
- code
short_text: >-
  A configuration file's path below the data home or the project root, as the project writes it:
  `user_algos/my_algo/my_set.json`.
---

The folder belongs to it, because file names repeat. A run records it, and the config directory and
a `directory` grant name a file by it. A command, a variant and a profile accept a shorter form
where only one file fits. Not the *config snapshot*, which is the file name alone, and not the name
a file declares inside itself (`scenario_set_name`, `profile_name`). See
[Naming a configuration](../../docs/user_configs_override_system.md#naming-a-configuration).

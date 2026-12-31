---
id: configuration-layer
article_kind: term
title: configuration layer
qualifier: '`rendered_config_layers`'
audience:
- algo
- code
- consumer
code: python/framework/types/config_types/config_layer_types.py::ConfigLayer
short_text: >-
  Any source a configuration value can come from: a model's default (`code_default`), a shipped
  file, the operator's workspace copy of it, a scenario set's own top level (`scenario_set`, for its
  declarations such as `run_purpose`), its `global` block, a scenario, a variant, a profile, what
  the start works out itself (`resolved`), or a flag an AutoTrader session was started with
  (`command_line`).
served_document: rendered-config
served_heading: 'The layers'
---

Each pipeline declares the order it lays them in, and every merge step names the one it lays; a
carry-over check names the layer a changed value came from. The *cascade* is the part its merge
steps lay. See
[The layers, named in the code](../../docs/config_cascade_guide.md#the-layers-named-in-the-code).

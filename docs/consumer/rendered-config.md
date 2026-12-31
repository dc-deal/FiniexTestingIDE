# The configuration a run ran with, and where each value came from

The file a run was given is not what it ran with. The application's own settings are merged in
under it, every setting nobody wrote takes its default, and a scenario or a stress variant lays its
values on top. A reader who holds only the file cannot say which spread, which safety limit or
which latency a run used, nor who set it. This route serves the result, and beside it the source of
every value.

**Routes**

```
GET /api/v1/reports/runs/{run_id}/rendered-config
```

**What is not here:** the file as it was given, which is [config](/api/v1/docs/config). The symbol
specifications and fees the run traded under are on [broker](/api/v1/docs/broker), and what the run
did with all of it is on [run summary](/api/v1/docs/run-summary).

## The fields

| Field | Meaning |
|---|---|
| `run_id` | the run this configuration was served for |
| `rendered_config_id` | the id of the configuration, as the run's [header](/api/v1/docs/run-header) names it |
| `rendered_config` | the configuration the run ran with |
| `rendered_config_layers_id` | the id of the document that says where each value came from, as the header names it; null where the run recorded none |
| `rendered_config_layers` | the source of each value, in the shape of `rendered_config`; null where it cannot be served |

## Two documents of one shape

A value and its source stand at the same path, one in each document:

```json
{
  "run_id": "20261229_101500_ab12cd34",
  "rendered_config_id": "0d4e…",
  "rendered_config": {
    "kind": "scenario_set_rendered",
    "scenarios": { "my_window_01": {
      "stress_test_config": { "reject_open_order": { "enabled": true, "probability": 0.33, "seed": 42 } },
      "trade_simulator_config": { "balances": { "USD": 10000 } }
    } }
  },
  "rendered_config_layers_id": "5b8e…",
  "rendered_config_layers": {
    "scenarios": { "my_window_01": {
      "stress_test_config": { "reject_open_order": { "enabled": "variant", "probability": "variant", "seed": "code_default" } },
      "trade_simulator_config": { "balances": "scenario_set_global" }
    } }
  }
}
```

Read it from the top: follow a value's path through `rendered_config_layers` until you meet a text.
That text is the layer, and **it holds for everything below that point**. `balances` above is
replaced as a whole and never merged, so one layer stands for all currencies. A list is one value
too, whatever it holds.

Two keys at the top have no layer, because nobody set them: `kind`, which says which of the two
shapes this is, and `variant`, which a stress variant's run carries to name its base.

`kind` is `scenario_set_rendered` for a backtest, with one entry per scenario under `scenarios`, and
`autotrader_rendered` for an AutoTrader session, with the profile's sections under `blocks`, the
strategy under `strategy_config` and the broker's settings under `market_entry`. A sweep's
combination is a run of its own, so it serves its own parameters here.

## The layers

| Layer | Who set the value |
|---|---|
| `code_default` | nobody: no file sets it, and the setting's own default applies |
| `app_config` | the application's settings as shipped |
| `app_config_workspace` | the operator's own copy of the application's settings |
| `market_config` | the broker and market settings as shipped |
| `market_config_workspace` | the operator's own copy of the broker and market settings |
| `scenario_set` | the scenario set, for what it declares about itself, such as its purpose |
| `scenario_set_global` | the scenario set's `global` block, which every scenario inherits |
| `scenario` | the scenario itself |
| `variant` | the stress variant, or a sweep's combination |
| `profile` | the AutoTrader profile |
| `resolved` | the start of the run, which worked it out from other values |
| `command_line` | an option the session was started with |

A layer names a kind of source, never a file. Which file stood behind the `scenario_set` layers,
`scenario` or `profile` is `configuration_name` on [config](/api/v1/docs/config). For a stress variant
that name is the variant's own, and its base is named in `rendered_config.variant.base_scenario_set`.

## What a stress variant changed

In the run of a stress variant, every value with the layer `variant` was set by the variant. That
includes one it set to what the base already held. What the base file itself held there is in
`base_scenario_set_content` on [config](/api/v1/docs/config) — as that file writes it, so a value
the base leaves to a default is not in it.

## Why the layers are null

`rendered_config_layers` is null in three cases, and the values are served all the same:

- **The run is older than the record.** Runs before contract 75 name no layers, and
  `rendered_config_layers_id` is null too.
- **The layers could not be recorded** when the run started. `rendered_config_layers_id` is null here
  as well, and the run's own log says so.
- **The recorded document is gone**, or describes another configuration than the one the run names.
  Then `rendered_config_layers_id` still holds an id.

A layer is never guessed: a source nobody recorded is not worked out again from today's files.

## The ids name what was recorded

Both ids are SHA256 values over the documents as the run recorded them. Two runs naming the same
`rendered_config_id` have the same document, which is not all a run depends on: the symbol
specifications have an id of their own, `broker_config_id` on [broker](/api/v1/docs/broker), and the
market data is described on the [run header](/api/v1/docs/run-header).

An absolute path in a value — a strategy given as a
file, a folder a session keeps its state in — is served without the machine's layout: relative to
the repository it lies in, otherwise as its file name. So a
body holding such a path does not hash to its id: compare ids with ids, not a body with an id. A path
inside a sentence, such as a comment, is text and served as it stands; a text that begins like an
absolute path is read as one.

## Refusals

| `error` | What it means |
|---|---|
| `run_not_found` (404) | no such run in the run index |
| `run_header_missing` (404) | the run is listed, and the file that names its documents is missing |
| `rendered_config_missing` (404) | the run has no rendered configuration on record: it is older than the record, or the document could not be kept or is gone |
| `artifact_unreadable` (409) | the run's header or one of the two documents exists and is damaged or no longer matches |

`rendered_config_missing` is ordinary for an old run, and [config](/api/v1/docs/config) may still
serve the file such a run was given. The whole refusal vocabulary is in
[errors](/api/v1/docs/errors).

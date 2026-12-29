# The configuration directory

The run index tells you what ran. It cannot tell you what *can* run: a configuration nobody has
used yet has no run to appear under, and the file somebody is editing at this moment does not even
parse. This section is the other list — every scenario set and every AutoTrader profile a run can
be started from, what each one declares, and what the newest run started from it did.

**Routes**

```
GET /api/v1/directory
GET /api/v1/directory/entry?configuration_name=<name>
```

**What is not here:** the configuration a given run was actually commissioned with. A row says
what a file declares *today*; what a run was handed is frozen under that run's own id — see
[config](/api/v1/docs/config) and [runs](/api/v1/docs/runs).

## A row is a file, read and not validated

```json
{ "key": ["configuration_name"], "rows": [ ... ], "count": 31 }
```

Newest-changed first, and only the configurations your token holds a grant on: `directory:*` shows
every one, `directory:configs/scenario_sets/my_set.json` that one. `count` counts the rows you were
served. See [row keys](/api/v1/docs/row-keys).

`read_status` is `readable` or `unreadable`, with `reason` saying why, null on a file that was read. It is never a validation verdict
— validation happens when a run starts; this list only reads. **A file being edited is
`unreadable` for minutes at a time, and that is a state to show rather than an error to raise.**

`kind` is `scenario_set` or `autotrader_profile`, and null where the file could not be read.

## What a run would refuse

A file can be read and still hold something no run accepts: a misspelt key, a section of the wrong
shape. `config_conflicts` lists what the files show of that without being loaded, one entry per
section:

```json
{ "read_status": "readable",
  "config_conflicts": [
    { "conflict_id": "unknown_key",
      "message": "Unknown keys in scenario[monday]: stress_test_confg — …" } ] }
```

Branch on `conflict_id` and show `message`, whose wording may change at any time:

| `conflict_id` | What is wrong |
|---|---|
| `unknown_key` | a section holds a key nobody reads — nearly always a typing error |
| `malformed_section` | a section or a declaration does not have the shape it must have, such as a list where an object belongs |
| `variant_kind_unknown` | a file names a base and does not say which kind of variant it is, or names a kind that does not exist |
| `section_not_allowed` | a variant changes a section its kind may not change |
| `base_not_found` | no scenario set goes by the name the variant gives its base |
| `base_name_ambiguous` | several files go by that name |
| `base_not_a_scenario_set` | the base is another kind of file, or its text cannot be parsed |
| `base_is_a_variant` | the base is a variant itself |
| `base_refused` | the base has a conflict of its own, or is `unreadable` for another reason |

A variant shows the first of its own only; a scenario set and a profile show every one. A scenario
switched off is not judged, because no run reads it.

**An empty list is no promise that a run starts.** A missing field, a value of the wrong type, a
parameter a strategy does not know, a comment in a section that takes none and a fault in the
application's own settings show only when the file is loaded.

## A stress variant

A stress variant is a small file that names a scenario set as its base and lays a stress test over
every scenario of it. A scenario-set run starts it, so its `kind` is `scenario_set`, and two fields say
what it is:

```json
{ "configuration_name": "configs/scenario_sets/my_set_stress.json",
  "kind": "scenario_set", "variant_kind": "stress_variant",
  "base_configuration_name": "configs/scenario_sets/my_set.json" }
```

`name`, `modified_at`, `config_description` and the runs are the variant's own. Everything else it
declares — scenarios, symbols, brokers, strategy, `run_purpose` — is its **base's**, read again each time
the list is refreshed, because the variant runs whatever its base says at that moment. So its row can
change while its `modified_at` does not.

`variant_kind` is null for a file that is no variant, and for one whose kind is not known, which a
conflict then says. `base_configuration_name` is null for a file that is no variant, and where the base
cannot be used — not found, named ambiguously, or no scenario set: the scenario counts then read 0 and
`run_purpose` is null.

A token granted a variant alone sees its base's name and what the base declares, but not the base's own
row.

A parameter search over a scenario set is no row: it starts many runs, not one, and each of them counts
on the scenario set it was made from.

## Which file it is

`configuration_name` is the file's path in the project it belongs to, always with forward slashes,
the last segment being the file name:

```json
{ "configuration_name": "configs/autotrader_profiles/mock/my_bot.json", "config_origin": "configs" }
```

The folder belongs to the name because **file names repeat**: a profile and its rehearsal may both
be called `my_bot.json`, and they are two rows, each with its own runs. Take the whole name as the
key and as the address, and cut it to its last segment only for display.

`config_origin` is which of the three places it lives in: `configs`, shipped with the application, or
`user_configs` and `user_algos`, the operator's own. A folder name the operator chose is served as
part of the name; **where on disk the project lies never is.**

A file outside the project has no slash in its name, only its file name. Where several such files
share one, they are ONE row, `unreadable`, and the reason says how many: a run of one could not be
told from a run of another.

## What the file declares

Read from the file's own JSON, after the per-scenario cascade that gives each scenario its
strategy settings:

| Field | Meaning |
|---|---|
| `name` | the scenario set's or the profile's own declared name; a variant's file name without its ending |
| `modified_at` | when the file last changed, an ISO timestamp in UTC |
| `scenarios_declared` · `scenarios_enabled` | every scenario the file names, and the ones that would actually run |
| `symbols` | the distinct symbols of the enabled scenarios |
| `data_broker_types` · `market_types` | the brokers whose archives those scenarios read, and what those brokers are |
| `decision_logics` · `workers` | the distinct strategy components they resolve to |
| `run_purpose` | what runs started from the file are FOR — `regular`, `fixture` or `certificate` |
| `config_description` | why the configuration exists, in its own words — Markdown allowed |

A profile is one unit: both of its scenario counts read 1.

`run_purpose` is `regular` when the file declares nothing, and null when the file could not be
read. A file that misspells it is `unreadable`, with the allowed values in `reason` — the same
refusal a run started from it would meet — and so is a file whose `config_origin` is not `configs` that
declares one at all: the user's own files always run as `regular`. What each value means is in
[run kinds](/api/v1/docs/run-kinds). `config_description` is null when the file has none; it is
written by whoever maintains the file, so render it as Markdown and treat it as prose, not as a
field to parse.

`data_broker_types` is the broker whose **archive** is read, which for a profile is the broker its
scenario settings name, or its own broker where they name none. It has been called this since
contract 16, so that one word means one thing across this API.

`market_types` is `crypto`, `forex`, or `unknown` for a broker this server has no market type
configured for.

Three fields describe a profile only and are null for a scenario set, a variant included:

- `bot_id` — the bot's declared identity
- `adapter_type` — `mock` or `live`
- `dry_run_declared` — three-state. `true` and `false` are what the profile declares; **null means
  it declares nothing**, so the venue's own default applies and is resolved when the session
  starts. It is not `false`. See [nulls](/api/v1/docs/nulls), and
  [run kinds](/api/v1/docs/run-kinds) for what the resolved answer means.

## What has been run from it

| Field | Meaning |
|---|---|
| `run_count` | runs on record that were started from this file |
| `last_run_at` · `last_run_id` | when the newest of them started, and its id; null where there is none |
| `last_run_figures` | what that newest run did |

The figures are matched out of the run index on the `configuration_name` a run recorded and on the
run's type, so a run whose records have been pruned no longer counts here. Neither does a run
recorded before contract 77 whose file is not known any more: its `configuration_name` is null on
[runs](/api/v1/docs/runs), and it is counted on no row rather than on a guessed one. A renamed or
moved file is a new configuration, and starts at 0.

`last_run_figures` is the same shape the run index serves on each of its rows — `results` per
account currency, `run_outcome` and the warning and error counts, the ledger join contract 15
added there. It is null when there is no run at all, and also when the ledger holds nothing for
the newest one.
[Runs](/api/v1/docs/runs) explains those figures and the three states of `results`.

`run_count: 0` is an answer and not a gap. A configuration that has never been used is precisely
what this list exists to show.

## How fresh a row is

The list is served from a cache refreshed at most every 30 seconds. `?refresh=true` walks the
configuration roots now instead. Reading changes nothing but that cache.

## One file in detail

`GET /api/v1/directory/entry` takes the `configuration_name` exactly as the list spells it, as a
query parameter because it holds slashes — `?configuration_name=configs/scenario_sets/my_set.json`,
percent-encoded or not. A file name alone finds nothing. It answers with three things: `row`, the file's
row as the list serves it; `scenarios`, read **fresh** from the file — a variant's from its base's; and
`runs`, the ids of the runs started from it, newest first.

`scenarios` is keyed by `name` and is empty both for a profile and for an unreadable file. One
scenario says:

| Field | Meaning |
|---|---|
| `name` · `symbol` | the scenario, and what it trades; a scenario the file gives no name has a null one, and nothing tells two of them apart |
| `data_broker_type` · `market_type` | whose archive it reads, and what that venue is |
| `start` · `end` | its window as written; `end` is null where the window is open |
| `max_ticks` | its tick cap, null where it runs by time instead |
| `enabled` | false where the set switches it off |
| `decision_logic` | its strategy after the cascade |

A name no file goes by is `404 config_file_not_found`. A name your token holds no grant on is
`403 forbidden`, whether or not there is such a file — see [errors](/api/v1/docs/errors).

## How absence reads here

What a row has nothing to say about is null, never an empty string: the `bot_id` of a scenario set, the
`last_run_id` of a file nothing was run from, the `end` of an open window. A text the file declares as
empty is null too. A list with nothing in it is `[]`.

Two of these nulls are easily read as something else. A null `dry_run_declared` is not `false`, and a null
`last_run_figures` beside a `last_run_id` means that the newest run left no figures, not that nothing
ran.

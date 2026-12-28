# `user_configs/` Override System

**How personal workspace overrides on top of the committed `configs/` defaults are resolved.**

The application has two distinct override mechanisms that share the `user_configs/` folder. They look similar from the outside but follow different rules — understanding the split prevents surprises.

---

## TL;DR

| If you want to ... | Override file goes to | Behaviour |
|---|---|---|
| Tweak one or two settings inside a shared config | `user_configs/<name>.json` | **Content-merge** — only the keys you set override the base, the rest is inherited |
| Use your own version of a discrete file (credentials, scenario set, AutoTrader profile) | `user_configs/<subfolder>/<file>.json` | **File-replace** — your file is used instead of the base file, no merging |

The two systems are independent. Don't expect content-merge for credentials, and don't expect file-replace for `app_config.json`.

---

## System A — Content-Merge (shared config files)

These configs follow the merge pattern. Each has a base in `configs/` and an optional override in `user_configs/` with the same filename:

| Config | Base | User override | Pydantic schema |
|---|---|---|---|
| App config | `configs/app_config.json` | `user_configs/app_config.json` | `AppConfig` |
| Market config | `configs/market_config.json` | `user_configs/market_config.json` | `MarketConfig` |
| Import config | `configs/import_config.json` | `user_configs/import_config.json` | — |
| Test config | `configs/test_config.json` | `user_configs/test_config.json` | — |
| Discoveries config | `configs/discoveries/discoveries_config.json` | `user_configs/discoveries_config.json` | — |
| Generator config | `configs/generator/generator_config.json` | `user_configs/generator_config.json` | — |
| Sentiment config | `configs/sentiment_config.json` | `user_configs/sentiment_config.json` | `SentimentConfig` |
| Composite definition | `configs/composite_definition.json` | `user_configs/composite_definition.json` | `CompositeDefinitionConfig` |
| Data origins | `configs/data_origins.json` | `user_configs/data_origins.json` | `DataOriginConfig` |

### Merge rules

Implemented in [`python/configuration/cascade/config_merge_walk.py`](../python/configuration/cascade/config_merge_walk.py) by `deep_merge()`.

**1. Dicts are merged recursively.**
Override only the keys you want to change — the rest stays at the base value.

```json
// base
{ "logging": { "level": "INFO", "color": true } }

// user override
{ "logging": { "level": "DEBUG" } }

// merged
{ "logging": { "level": "DEBUG", "color": true } }
```

**2. Primitives and plain lists are replaced wholesale.**
A list in the override completely replaces the list in the base. There is no element-wise merging by default.

```json
// base
{ "paths": { "user_algo_dirs": ["user_algos/"] } }

// user override
{ "paths": { "user_algo_dirs": ["/ext_algos"] } }

// merged → "user_algos/" is lost!
{ "paths": { "user_algo_dirs": ["/ext_algos"] } }
```

→ When overriding a list, include all base entries you want to keep.

**3. Atomic keys are replaced wholesale even if they are dicts.**
Used for keys whose contents must not be cherry-picked (e.g. `balances` in `trade_simulator_config` — a scenario that sets `{"JPY": 50000}` must not inherit `{"EUR": 10000}`). The configuration's table of merge rules names it `ATOMIC`.

**4. Lists-of-dicts can be merged by identifier (opt-in).**
The table gives such a list the rule `MergeByKey('identifier_key')`. Its entries are then matched by the identifier value, deep-merged per entry, and base-only entries are preserved.

Currently used for the `brokers` list in `market_config.json` — matched by `broker_type`. This is why a minimal `user_configs/market_config.json` works:

```json
{
    "brokers": [
        {
            "broker_type": "kraken_spot",
            "dry_run": false
        }
    ]
}
```

The `mt5` broker from the base config is preserved, only `kraken_spot.dry_run` is updated. An override entry without the identifier raises `ValueError` with a clear message.

`app_config.json` and `market_config.json` declare the rule of every free mapping and every list; the
tables stand in [config_cascade_guide.md](config_cascade_guide.md#how-each-key-is-merged). The other
files above merge by the first two rules alone.

### Test isolation

Test runs set the env var `FINIEX_CONFIG_ISOLATION=1` (handled in [`tests/conftest.py`](../tests/conftest.py)). With this active, all loaders skip the `user_configs/` step — the personal workspace must never bleed into the deterministic test suite.

---

## System B — File-Replace (discrete files)

These resources are not merged in content. The loader checks whether the user file exists; if yes, it is used instead of the base file. Otherwise the base file applies.

| Resource | Base folder | User folder | Resolution |
|---|---|---|---|
| Credentials | `configs/credentials/<file>.json` | `user_configs/credentials/<file>.json` | User file wins if present (per-filename check) |
| AutoTrader profiles | `configs/autotrader_profiles/.../*.json` | `user_configs/autotrader_profiles/.../*.json` | Each profile is standalone — no merging across folders |
| Scenario sets | `configs/scenario_sets/*.json` | `user_configs/scenario_sets/*.json` | Each set is standalone — see *Naming a configuration* below |

### Naming a configuration

A scenario set, a sweep spec, the base a variant names and the backtest a profile names
(`tested_by`) are all given the same way. The full name is the file's path as the project writes
it, below the data home or the project root. A file name, or the last folders with it, is enough
where only one file fits:

```bash
python python/cli/strategy_runner_cli.py run user_algos/my_algo/my_set.json   # the full name
python python/cli/strategy_runner_cli.py run my_algo/my_set.json              # its last folder and file name
python python/cli/strategy_runner_cli.py run my_set.json                      # the file name alone
```

Where several files fit, nothing runs and the error lists them:

```
'my_set.json' is the name of 2 configuration files: configs/scenario_sets/my_set.json,
user_algos/my_algo/my_set.json. Name the one you mean by its path.
```

So a copy of a shipped scenario set under `user_configs/` or an algo directory does not replace the
shipped one: with both there, the file name alone no longer says which one is meant. Give the copy
a name of its own, or name it by its path.

An AutoTrader profile is always given by its path.

The full name is also what a run records (`configuration_name` in its header) and what the
[config directory](consumer/directory.md) lists a file under, so a run of the copy is never counted as
a run of the shipped file.

Don't mix this with System A. A partial credentials file under `user_configs/credentials/` would not merge against the base file — it would simply be the new full credentials file.

---

## Adding a new override-aware config

For System A:

1. Place the base JSON under `configs/<name>.json`.
2. Add a loader class under [`python/configuration/`](../python/configuration/) following the
   existing pattern (see
   [`market_config_loader.py`](../python/configuration/market_config_loader.py) as the most
   feature-complete example — it merges a list by key).
3. Add a Pydantic model under [`python/framework/types/config_types/`](../python/framework/types/config_types/) for schema + defaults. Validate the merged dict with `validate_merged_config()` from `config_check_utils.py`.
4. If the config has a list-of-dicts that should merge element-wise (e.g. `brokers`), or a dict that must be replaced whole, declare its rule in a `MERGE_RULES` table and pass it to `read_with_workspace_twin(rules=…)`.

For System B: place the file in the matching subfolder. The discovery logic in the consuming code (credentials cascade, profile finder, scenario set finder) handles the rest.

---

## Not an override — a file the app writes itself

`user_configs/host_identity.json` belongs to neither system. It has no base in `configs/` and is
not written by hand: the first start that needs it mints the installation's identity into it
(#551). It lives here because this folder is gitignored and survives a container rebuild — a
tracked copy would give every clone the same identity. Keep it: a deleted file gives the next start
a new identity, and a damaged one refuses the start rather than being replaced. Under test
isolation it is neither read nor written. See
[Run Origin and Code Identity](architecture/run_origin_and_code_identity.md#the-origin--who-started-the-run-for-whom-and-where).

---

## Where the folder lives — the data home

On a development machine `user_configs/` is the folder in the checkout. A server that deploys
each release into a new code tree keeps it apart from the code instead, in the directory the
environment variable `FINIEX_DATA_HOME` names (#598): the workspace is then
`$FINIEX_DATA_HOME/user_configs/`, and both systems above read from there — the merge override
files, the credentials, the profiles and scenario sets, the host identity. The tracked side does
not move: `configs/` belongs to the code tree, so a new release brings its own defaults and keeps
your overrides. Unset, the working directory is the home and nothing changes. See
[Unattended Operation](autotrader/unattended_operation.md#a-deploy--a-restart-into-a-new-code-tree).

---

## Related docs

- [Config Cascade Guide](config_cascade_guide.md) — the scenario-set cascade (`app_config → global → scenario`) which is a separate, content-internal system on top of merged `app_config.json`.
- [Broker Config Guide](broker_config_guide.md) — broker-specific config files referenced from `market_config.json`.
- [AutoTrader Configuration](autotrader/autotrader_configuration.md) — AutoTrader profile cascade (`app_config.autotrader → profile`).

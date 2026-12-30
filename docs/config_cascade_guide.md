# FiniexTestingIDE - Configuration Cascade System

**Complete documentation of the hierarchical parameter override system**

---

## 📋 Table of Contents

1. [Quick Reference](#-quick-reference)
2. [Overview](#-overview)
3. [Configuration Hierarchy](#-configuration-hierarchy)
4. [The Cascade Chain](#-the-cascade-chain)
5. [Cascading Parameters](#-cascading-parameters)
6. [Variants — a File Derived from a Scenario Set](#-variants--a-file-derived-from-a-scenario-set)
7. [What a File Shows Before a Run](#-what-a-file-shows-before-a-run)
8. [Non-Cascading Parameters](#-non-cascading-parameters)
9. [What a Run Shows at Its Start](#-what-a-run-shows-at-its-start)
10. [Examples](#-examples)
11. [Best Practices](#-best-practices)

---

## ⚡ Quick Reference

| Config Area | Cascade Levels | Chain | Overridable per Scenario |
|---|---|---|---|
| `strategy_config.workers` | 2 | global → scenario | Yes (per-parameter) |
| `strategy_config.decision_logic_config` | 2 | global → scenario | Yes (per-parameter) |
| `execution_config` | 3 | app_config → global → scenario | Yes (per-parameter) |
| `trade_simulator_config` | 3 | app_config → global → scenario | Yes (per-parameter) |
| `stress_test_config` | 2 | global → scenario | Yes (per-parameter) |
| `order_guard` | 2 | global → scenario | Yes (per-parameter) |
| `strategy_config.decision_logic_type` | 1 | global only | No |
| `strategy_config.worker_instances` | 1 | global only | No |
| Top-level properties (scenario_name, symbol, dates) | — | scenario only | N/A (scenario-specific) |

A variant file lays one more layer over a whole set — a sweep's grid over `strategy_config`, a
stress variant over `stress_test_config` — see [Variants](#-variants--a-file-derived-from-a-scenario-set).

---

> **Key validation:** Both loaders check for unknown keys in each config section *before* the merge.
> A typo like `tick_processing_budget_mss` produces a WARNING with full level provenance
> (e.g. `global.execution_config` or `scenario[BTCUSD_01].execution_config`).
> `strategy_config` is excluded — it has an open user-defined schema.

> **Note:** This document describes the **backtesting scenario cascade** (app → global → scenario).
>
> The AutoTrader pipeline has its own 2-level cascade (`app_config.autotrader` → profile) — documented in [autotrader_configuration.md](autotrader/autotrader_configuration.md).
>
> For **application-level configuration overrides** (app_config.json, market_config.json, etc.), see the dedicated [user_configs/ Override System](user_configs_override_system.md) doc.
>
> These are three separate systems:
> - **user_configs/** - Override base application settings (gitignored, personal) — see [user_configs_override_system.md](user_configs_override_system.md)
> - **Scenario cascade** - Backtesting scenario configuration inheritance (this document)
> - **AutoTrader cascade** - AutoTrader profile defaults inheritance

---

## 🧪 Test Coverage

The `execution_config` lane is regression-protected by a dedicated test suite —
black-box loader tests with JSON fixtures, covering all three cascade levels, the
nested `performance_tracking` sub-group merge, and the unknown-key safety net.

→ **[Config Cascade Tests](tests/framework/config_cascade_tests.md)** —
when you change anything that touches the cascade machinery (`deep_merge`,
loader merge logic, Pydantic schemas, known-key sets), re-run this suite first.

Other cascade lanes (`trade_simulator_config`, `order_guard`, `stress_test_config`,
`strategy_config.workers`) are not yet covered by dedicated tests and rely on E2E
coverage in the simulation suites. The variant layer above them has its own tests,
`test_config_variants.py` in the same suite, and the layer each value of every block came from is
held by `test_value_layers.py`.

---

## 🎯 Overview

FiniexTestingIDE uses a **three-level configuration hierarchy** to manage parameters:

1. **App Config** (`app_config.json`) - Application-wide settings and flags
2. **Scenario Set Global** (`scenario_set.json → global`) - Base values for all scenarios
3. **Scenario Overrides** (`scenario_set.json → scenarios[i]`) - Per-scenario parameter changes

This system enables:
- ✅ **DRY Configuration** - Define once, inherit everywhere
- ✅ **Selective Overrides** - Change only what differs per scenario
- ✅ **Clear Visibility** - Automatic detection and logging of parameter changes
- ✅ **Parameter-Centric Testing** - Easy to test multiple parameter combinations

---

## 📊 Configuration Hierarchy

### Level 1: `app_config.json` (App-Wide Settings)

**Location:** `configs/app_config.json`

**Purpose:** Application-wide defaults and feature flags

**Scope:** Entire application. Only two blocks enter the scenario cascade, as its level 1:
`backtesting.execution.default_scenario_execution_config` and
`backtesting.default_trade_simulator_config`. Everything else here is app-level configuration.

```json
{
  "version": "1.2.1",
  "console_logging": {
    "enabled": true,
    "log_level": "INFO",
    "scenario": { ... },
    "summary": { ... }
  },
  "file_logging": { ... },
  "paths": {
    "data_processed": "data/processed",
    "user_algo_dirs": ["user_algos/"]
  },
  "history": { ... },
  "autotrader": { ... },
  "backtesting": {
    "execution": {
      "parallel_scenarios": true,
      "max_parallel_scenarios": 99,
      "default_scenario_execution_config": { ... }
    },
    "default_trade_simulator_config": { ... },
    "monitoring": { ... },
    "data_validation": { ... },
    "paths": {
      "scenario_sets": "configs/scenario_sets",
      "brokers": "configs/brokers",
      "generator_template": "configs/generator/template_scenario_set_header.json",
      "generator_output": "configs/scenario_sets"
    }
  }
}
```

**Key Points:**
- ⚠️ **Only two blocks are inherited by scenarios** -
  `backtesting.execution.default_scenario_execution_config` and
  `backtesting.default_trade_simulator_config` are level 1 of the cascade; the rest is app-level
  configuration
- ✅ **Loaded at app boot** - Singleton pattern (AppConfigLoader)
- ✅ **Controls behavior** - Logging, paths and the application's own switches
- ✅ **Default paths** - Where to find scenario sets, data, etc.
- ✅ **`summary.detail`** - When `false`, console batch summary shows only aggregated sections (no per-scenario detail blocks). File logging always gets the full summary regardless of this setting. Default: `false`
- ✅ **`summary.show_global_log`** - When `false`, the global log buffer is not flushed to console. Default: `false`
- ✅ **`summary.scenario_detail_threshold`** - Above this scenario count, scenario grid collapses to compact list (failures only), and other lists (broker scenarios, budget warnings, overhead) are truncated. Default: `9`

---

### Level 2: `scenario_set.json → global` (Base Values)

**Location:** `configs/scenario_sets/{name}.json → global`

**Purpose:** Base parameter values inherited by all scenarios in this set

**Scope:** All scenarios in this scenario set

```json
{
  "global": {
    "strategy_config": {
      "decision_logic_type": "CORE/aggressive_trend",
      "worker_instances": {
        "rsi_fast": "CORE/rsi",
        "bollinger_main": "CORE/bollinger"
      },
      "workers": {
        "rsi_fast": {
          "periods": { "M5": 14 }
        },
        "bollinger_main": {
          "periods": { "M5": 20 },
          "deviation": 2.0
        }
      },
      "decision_logic_config": {
        "rsi_buy_threshold": 30,
        "rsi_sell_threshold": 70,
        "min_confidence": 0.6
      }
    },
    "execution_config": {
      "parallel_workers": true,
      "worker_parallel_threshold_ms": 1.0,
      "adaptive_parallelization": true
    },
    "trade_simulator_config": {
      "balances": { "EUR": 10000 }
    }
  }
}
```

**Key Points:**
- ✅ **worker_instances** - Defines which worker instances exist (instance_name → worker_type)
- ✅ **workers** - Parameters for each worker instance (indexed by instance_name)
- ✅ **Inherited by all scenarios** - Base values for this scenario set
- ✅ **Can be overridden** - Scenarios can change individual parameters
- ✅ **Extracted from first scenario** - When saving, global config comes from scenarios[0]

---

### Level 3: `scenario_set.json → scenarios[i]` (Overrides)

**Location:** `configs/scenario_sets/{name}.json → scenarios[i]`

**Purpose:** Per-scenario parameter overrides

**Scope:** Individual scenario only

```json
{
  "scenarios": [
    {
      "scenario_name": "EURUSD_window_02",
      "symbol": "EURUSD",
      "start_date": "2025-09-19",
      "end_date": "2025-09-21",
      "max_ticks": 4000,
      "strategy_config": {
        "workers": {
          "rsi_fast": {
            "periods": { "M5": 5 }
          }
        },
        "decision_logic_config": {
          "min_confidence": 0.8
        }
      },
      "execution_config": {
        "parallel_workers": false
      },
      "trade_simulator_config": {}
    }
  ]
}
```

**Key Points:**
- ✅ **Only overrides** - Empty sections (`{}`) mean "use global"
- ✅ **Per-parameter merge** - `workers.rsi_fast.periods.M5: 5` overrides only that timeframe's period;
  `periods` is deep-merged, so a scenario naming a DIFFERENT timeframe adds it beside the global one
  rather than replacing it
- ✅ **worker_instances NOT overridable** - Worker architecture is global only
- ✅ **Shown at the start** - What a scenario sets over its set's `global`, see
  [What a Run Shows at Its Start](#-what-a-run-shows-at-its-start)

---

## 🔗 The Cascade Chain

### Boot Sequence

```
┌──────────────────────────────────────────────────────────┐
│ 1. APP BOOT                                             │
│    AppConfigLoader.__init__()                           │
│    ├─ Load app_config.json                              │
│    ├─ Initialize singleton                              │
│    └─ Provide the application settings                  │
└──────────────────────────────────────────────────────────┘
                          ↓
┌──────────────────────────────────────────────────────────┐
│ 2. SCENARIO LOADING                                     │
│    config_loader.load_config("eurusd_3_windows.json")  │
│    ├─ Load scenario_set.json                            │
│    ├─ Extract global configs                            │
│    │  ├─ global.strategy_config                         │
│    │  │  ├─ worker_instances (architecture)             │
│    │  │  └─ workers (parameters)                        │
│    │  ├─ global.execution_config                        │
│    │  └─ global.trade_simulator_config                  │
│    │                                                     │
│    └─ For each scenario:                                │
│       ├─ Merge configs (global + scenario overrides)    │
│       │  ├─ strategy_config.workers: Per-param merge    │
│       │  ├─ execution_config: Per-parameter merge       │
│       │  ├─ trade_simulator_config: Per-parameter merge │
│       │  ├─ stress_test_config: Per-parameter merge     │
│       │  └─ order_guard: Per-parameter merge            │
│       │                                                  │
│       ├─ Detect overrides (if warn_on_override)         │
│       │  └─ Log: ⚠️  Parameter overrides...             │
│       │                                                  │
│       └─ Create SingleScenario with merged config       │
└──────────────────────────────────────────────────────────┘
                          ↓
┌──────────────────────────────────────────────────────────┐
│ 3. SCENARIO EXECUTION                                   │
│    Each scenario runs with its merged configuration     │
└──────────────────────────────────────────────────────────┘
                          ↓
┌──────────────────────────────────────────────────────────┐
│ 4. SCENARIO SAVING (Optional)                           │
│    config_loader.save_config(scenarios, "output.json")  │
│    ├─ Extract global from scenarios[0]                  │
│    ├─ For each scenario:                                │
│    │  └─ Extract only overrides (vs global)             │
│    └─ Write JSON with minimal redundancy                │
└──────────────────────────────────────────────────────────┘
```

### The layers, named in the code

A merged value can come from more places than the three levels above: a model's default under
everything, the operator's workspace copy of `app_config.json` over the shipped one, a variant file
over a whole set. Each of them is a member of `ConfigLayer`
(`python/framework/types/config_types/config_layer_types.py`), and each pipeline lays them in a
declared order, from the bottom up — a later layer wins:

| Where | Layers, from the bottom up |
|---|---|
| `execution_config` | `CODE_DEFAULT` → `APP_CONFIG` → `APP_CONFIG_WORKSPACE` → `SCENARIO_SET_GLOBAL` → `SCENARIO` |
| `trade_simulator_config` | `CODE_DEFAULT` → `APP_CONFIG` → `APP_CONFIG_WORKSPACE` → `SCENARIO_SET_GLOBAL` → `SCENARIO` → `RESOLVED` |
| `strategy_config`, `stress_test_config` | `CODE_DEFAULT` → `SCENARIO_SET_GLOBAL` → `SCENARIO` → `VARIANT` |
| `order_guard_config` | `CODE_DEFAULT` → `SCENARIO_SET_GLOBAL` → `SCENARIO` |
| An AutoTrader session | `CODE_DEFAULT` → `APP_CONFIG` → `APP_CONFIG_WORKSPACE` → `PROFILE` → `RESOLVED` → `COMMAND_LINE` |
| A broker's entry, in both pipelines | `CODE_DEFAULT` → `MARKET_CONFIG` → `MARKET_CONFIG_WORKSPACE` |

`VARIANT` stands only under the blocks a variant kind may change: a sweep's grid changes
`strategy_config`, a stress variant `stress_test_config`. `RESOLVED` is what a loader works out
at the start rather than reads from one place: the AutoTrader loader's account currency and the
checks it switches off for a mock adapter (the drift audit, reconciliation, the API monitor, state
persistence, the Telegram alerts and the liveness ping, each unless the profile sets it), or the
balance in the quote currency that a Profile Run gives a generated window whose configuration
names none. `COMMAND_LINE` is a flag a session was started with that sets a value — `--display` and
`--delay` of `autotrader_cli.py run`; they are applied to the loaded configuration, after the
loader decided, so they stand last.

The workspace layer is read in one place, `read_with_workspace_twin`
(`python/configuration/workspace_twin_reader.py`). It is left out while the configuration is
isolated, which is how the test session keeps the operator's workspace from deciding a test's
outcome.

Every merge step names the layer it lays instead of calling `deep_merge` itself: `base_layer` for
the bottom layer of a block, `merge_layer(base, override, ConfigLayer.SCENARIO)` for one laid over
it, `fill_layer` for defaults filled in underneath, and `record_layer` for a value written outside
a merge, such as a sweep's grid value. `tests/framework/config/test_config_layers.py` reads the code
and fails on a merge step that names no layer, on a layer no step lays, and on a cascade method
that lays its layers out of its block's order.

The steps and the one walk behind them live in `python/configuration/cascade/config_merge_walk.py`,
beside the backtest's cascade (`backtest_cascade.py`, one merge method per block) and the AutoTrader
profile's (`autotrader_cascade.py`: the merge, what a mock adapter turns off, and the start's flags).
`market_cascade.py` and `app_config_cascade.py` declare the same for the two files both pipelines
read. The checks every loader needs with or without a cascade — unknown keys, types, documentation
keys — stay in `python/framework/utils/config_check_utils.py`.

### How each key is merged

A higher layer that sets a mapping can mean two things: change some of its entries, or replace it.
Each cascade unit says which, in one table (`MERGE_RULES`), by the path of the key:

| Rule | What the higher layer does |
|---|---|
| `DEEP` | opens the mapping: an entry it does not name is inherited |
| `ATOMIC` | replaces the mapping whole: one value, set by one layer |
| `WHOLE_LIST` | replaces the list whole |
| `MergeByKey(identifier)` | merges the list's entries one by one, matched by their identifier |

A block with fields of its own (`execution_config`, `safety`, …) always merges field by field and
needs no rule. A rule is written for what the application cannot know the entries of: a free mapping,
and a list.

| Configuration | Key | Rule |
|---|---|---|
| Backtest | `trade_simulator_config.balances` | `ATOMIC` |
| | `strategy_config` | `DEEP`, for every parameter alike |
| | `stress_test_config.stale_data_stress.events` | `WHOLE_LIST` |
| AutoTrader profile | `scenario_settings.balances` | `ATOMIC` |
| | `strategy_config` | `DEEP`, for every parameter alike |
| | `scenario_settings.stress_test_config` | `DEEP` |
| | `operator_alerts.telegram.endpoints` | `DEEP` |
| `market_config.json` | `brokers` | `MergeByKey('broker_type')` |
| | `market_rules` | `DEEP` |
| `app_config.json` | `backtesting.default_trade_simulator_config.balances` | `ATOMIC` |
| | `backtesting.data_validation.allowed_gap_categories`, `.admitted_origin_classes` | `WHOLE_LIST` |
| | `autotrader.operator_alerts.telegram.endpoints` | `DEEP` |
| | `docs_search.extra_commands` | `WHOLE_LIST` |
| | `docs_search.snapshot_stamps` | `DEEP` |
| | `paths.user_algo_dirs` | `WHOLE_LIST` |

The merge finds a key by its name, at any depth, so a strategy parameter that is a mapping named
`balances` would be replaced whole too. `tests/framework/config/test_merge_rules.py` holds each table
to its models: a new free mapping or list without a rule fails there.

The other files with a workspace copy — the composite definition, the sentiment sources, the data
origins, the data collector and the tools' own — are no layer of a run's configuration and declare
no table: their mappings merge deep and their lists are replaced.

### The rules, and where each one is met

| Rule | What happens | Where it is held |
|---|---|---|
| A key nobody reads | refused, and shown where the file is listed; one in `strategy_config` at the start of a batch | both loaders, before the merge; [What a file shows before a run](#-what-a-file-shows-before-a-run) |
| A value of the wrong type | refused | both loaders, after the merge |
| A comment, `_comment` or `_comment_<what>` | allowed in every object of a file, and dropped before the merge | both loaders, where the file is read; [Explain a file with a comment](#8-explain-a-file-with-a-comment) |
| A file name several files share | refused where a reference means it, with the list; a file's path always names one | the configuration name resolver |
| A variant changes a section its kind does not allow, names a variant as its base, or a base that is missing or no scenario set | refused, and shown where the file is listed | [Variants](#-variants--a-file-derived-from-a-scenario-set) |
| A mapping or a list no rule covers | a failing test, not a refusal at load | [How each key is merged](#how-each-key-is-merged); a strategy's own parameters all merge deep, one rule for all of them |
| A value repeats a file layer below it, or overrides it | a line at the run's start, never refused; not for a value written outside a merge, such as a sweep's | [What a run shows at its start](#-what-a-run-shows-at-its-start) |
| A variant's base changed after the variant last ran | two different ids: each run names the base it read | the `variant` block of the rendered configuration |
| Every value names its layer | recorded at the run's start and served; a record that fails costs the run nothing and is logged | [Which layer set each value](#which-layer-set-each-value) |

### Which layer set each value

The backtest cascade records, for every value of the five blocks above, the layer that set it. A
loaded scenario carries the record as `value_layers`, keyed by the block's name, and within a block
by the value's path:

```python
scenario.value_layers['execution_config'] == {
    ('parallel_workers',): ConfigLayer.APP_CONFIG,
    ('heartbeat_interval_ms',): ConfigLayer.SCENARIO_SET_GLOBAL,
    ('tick_processing_budget_ms',): ConfigLayer.SCENARIO,
}
```

One value is anything but a dict that holds values: a scalar, a list, an empty dict, or the whole
value of an atomic key such as `balances`. In a list a twin merges entry by entry — the brokers of
`market_config.json` — each field of an entry is one value, addressed by the entry's identifier
(`('brokers', 'kraken_spot', 'market_type')`). An empty block holds no value. A path is a tuple rather than
a dotted string, because a key may itself contain a dot.

The record is only as fine as the layers: it says that a value came from the scenario set's
`global` block, not from which line of it. Which file stood behind each layer is what the run's own
record keeps.

`merge_layer` and the plain `deep_merge` run the same walk, so recording the layers never changes a
value. The `app_config.json` defaults enter through `trace_layers`, which takes each value's layer
from the twin read of the file and marks a value the file does not set as `CODE_DEFAULT`. An empty
dict the file sets above values the model fills in claims none of them: the file set nothing there.

An AutoTrader session records its layers the same way. The loaded configuration carries
`value_layers`, keyed by the value's path in the profile; the rendered profile has a map beside it,
built by `render_profile_layers`, keyed by the value's path in the rendered document, the broker's
entry included:

```python
render_profile_layers(config, rendered) == {
    ('blocks', 'safety', 'max_drawdown_pct'): ConfigLayer.PROFILE,
    ('blocks', 'drift_audit', 'enabled'): ConfigLayer.RESOLVED,
    ('blocks', 'display', 'enabled'): ConfigLayer.COMMAND_LINE,
    ('strategy_config', 'decision_logic_config', 'rsi_overbought'): ConfigLayer.CODE_DEFAULT,
    ('market_entry', 'market_type'): ConfigLayer.MARKET_CONFIG_WORKSPACE,
    ...
}
```

Each section is traced with the merge rules of the merge that produced it: the profile cascade's
for the blocks and the strategy, so `balances` is one value, and the market configuration's for the
broker's entry, which replaces no mapping whole.

Neither map is part of the rendered profile or of `profile_hash`: which layer set a value is no
setting, and two sessions that run the same values are the same configuration. A carry-over
check reads the map to say where each changed value comes from now — what the operator edits to
undo the change. A value the starting session holds no value for has no origin. A map that
could not be built leaves the origin unknown, and the check says so rather than "no origin": the
session still runs and records what it runs with, because the map only labels.

**Every run keeps its map.** At its start, beside the rendered configuration, a run freezes a
second document of the run-config store, `rendered_config_layers`: the rendered document's shape
with the layer at each value, and `describes` naming the rendered document's id. The run header
names it as `rendered_config_layers_id`. A backtest's map covers what its rendered scenario set
holds: each scenario's fields (`scenario` where the set names them, `resolved` where a generator
profile made the window, `code_default` otherwise), its five blocks, the strategy, the broker's
entry and market rules, the run-level `backtesting` settings and the set's own declarations, such
as `run_purpose`, under the layer `scenario_set`. A leaf no file sets is `code_default`. A map
that cannot be built or frozen leaves the field null and the log says so; the run goes on, because
the map only labels what the rendered document already records. The API serves the two documents
together, one path reaching a value and its layer
([rendered config](consumer/rendered-config.md)).

---

## ✅ Cascading Parameters

These parameters support **per-parameter inheritance and overrides**:

### 1. `strategy_config.workers` (Per-Parameter Merge)

Worker parameters cascade **per worker instance, per parameter**. Each worker instance's parameters merge independently.

**Global:**
```json
"worker_instances": {
  "rsi_fast": "CORE/rsi",
  "bollinger_main": "CORE/bollinger"
},
"workers": {
  "rsi_fast": {
    "periods": { "M5": 14 }
  },
  "bollinger_main": {
    "periods": { "M5": 20 },
    "deviation": 2.0
  }
}
```

**Scenario Override:**
```json
"workers": {
  "rsi_fast": {
    "periods": { "M5": 5 }
  }
}
```

**Result (Merged):**
```json
"workers": {
  "rsi_fast": {
    "periods": { "M5": 5 }    // ← FROM SCENARIO
  },
  "bollinger_main": {
    "periods": { "M5": 20 },  // ← FROM GLOBAL (unchanged)
    "deviation": 2.0          // ← FROM GLOBAL (unchanged)
  }
}
```

**Override Log:**
```
⚠️  Parameter overrides in scenario 'EURUSD_window_02':
   └─ strategy_config.workers.rsi_fast.periods.M5: 14 → 5
```

**Important:** You cannot add new worker instances in scenarios. The `worker_instances` dict defines the architecture globally and cannot be overridden per scenario. You can only change parameters of existing instances.

---

### 2. `strategy_config.decision_logic_config` (Per-Parameter Merge)

DecisionLogic configuration parameters cascade individually. This allows fine-tuning strategy behavior per scenario.

**Global:**
```json
"decision_logic_config": {
  "rsi_buy_threshold": 30,
  "rsi_sell_threshold": 70,
  "min_confidence": 0.6
}
```

**Scenario Override:**
```json
"decision_logic_config": {
  "min_confidence": 0.8
}
```

**Result (Merged):**
```json
"decision_logic_config": {
  "rsi_buy_threshold": 30,    // ← FROM GLOBAL
  "rsi_sell_threshold": 70,   // ← FROM GLOBAL
  "min_confidence": 0.8   // ← FROM SCENARIO
}
```

**Override Log:**
```
⚠️  Parameter overrides in scenario 'EURUSD_window_02':
   └─ strategy_config.decision_logic_config.min_confidence: 0.6 → 0.8
```

---

### 3. `execution_config` (Per-Parameter Merge)

Execution settings cascade individually, allowing performance testing with different configurations.

**Global:**
```json
"execution_config": {
  "parallel_workers": true,
  "worker_parallel_threshold_ms": 1.0,
  "adaptive_parallelization": true,
  "performance_tracking": {
    "tick_loop_profiling": true,
    "worker_decision_tracking": false
  }
}
```

**Scenario Override:**
```json
"execution_config": {
  "parallel_workers": false,
  "performance_tracking": {
    "worker_decision_tracking": true
  }
}
```

**Result (Merged):**
```json
"execution_config": {
  "parallel_workers": false,             // ← FROM SCENARIO
  "worker_parallel_threshold_ms": 1.0,   // ← FROM GLOBAL
  "adaptive_parallelization": true,      // ← FROM GLOBAL
  "performance_tracking": {
    "tick_loop_profiling": true,         // ← FROM GLOBAL (sub-group key-merged)
    "worker_decision_tracking": true     // ← FROM SCENARIO
  }
}
```

**Override Log:**
```
⚠️  Parameter overrides in scenario 'EURUSD_window_02':
   └─ execution_config.parallel_workers: true → false
   └─ execution_config.performance_tracking.worker_decision_tracking: false → true
```

> **Note:** `performance_tracking` is a **nested sub-group** validated by its own Pydantic model
> with `extra='forbid'`. Both switches inside the sub-group cascade independently — a scenario can
> flip one while inheriting the other from global. Architecture and reasoning: see
> [performance_tracking_layers.md](architecture/performance_tracking_layers.md).

> **Note:** `state_frames` is a second sub-group (`enabled`, `cadence_timeframe`), off by default. A
> scenario that switches it on records its state on the cadence's slots into
> `io/state_frames_{scenario}.jsonl` — the same frame a live session records, so the two can be laid
> side by side ([Live Telemetry](architecture/live_telemetry_architecture.md#the-recorded-state-frame--not-this-stream)).

> **Note:** `verification` is another sub-group: switches that by design change no result.
> `portfolio_cache: true` is the ordinary lazy marking of open positions; `false` keeps every
> position current at every event, so a run can be compared against the lazy one — what an algo
> reads must not differ ([Algo Masks](user_guides/algo_masks.md)).

---

### 4. `trade_simulator_config` (Per-Parameter Merge, 3-Level)

Trading simulator settings cascade individually (app_config → global → scenario), enabling testing
across different account configurations. App-level defaults are defined in
`app_config.json::backtesting.default_trade_simulator_config` and provide latency simulation ranges.

**App Defaults** (`app_config.json` → `backtesting.default_trade_simulator_config`):
```json
"backtesting": {
  "default_trade_simulator_config": {
    "inbound_latency_min_ms": 20,
    "inbound_latency_max_ms": 80,
    "modelled_spread_factor": 1.0
  }
}
```

`modelled_spread_factor` is the share of the estimated spread a tick recorded **without a quote**
is given as its quote: bid and ask sit half the estimated spread below and above the traded price,
so market orders, stops and closes cross it and open positions are marked at it. 1.0 charges the
estimate, 2.0 twice it, 0 leaves the ticks as recorded (bid = ask = the traded price). Ticks that
recorded a quote are never touched. The estimate per day comes from the trades themselves — see
the spread estimate in [Discovery System](discovery_system.md) — and each scenario's details say
what it was given. Set it per run in `global`, or per scenario; a sweep cannot vary it, so three
factors are three scenario sets.

**Global:**
```json
"trade_simulator_config": {
  "inbound_latency_max_ms": 120,
  "balances": { "EUR": 10000 }
}
```

**Scenario Override:**
```json
"trade_simulator_config": {
  "balances": { "JPY": 50000 }
}
```

**Result (Merged):**
```json
"trade_simulator_config": {
  "inbound_latency_max_ms": 120,   // ← FROM GLOBAL
  "balances": { "JPY": 50000 }  // ← ATOMIC REPLACE from scenario
}
```

> **Note:** `balances` is an **atomic key** — it is replaced entirely, never deep-merged.
> A scenario with `{"JPY": 50000}` does NOT inherit the global `{"EUR": 10000}`.
>
> **Optional:** `"account_currency": "JPY"` can be added to `trade_simulator_config` to explicitly set the P&L denomination currency. If omitted, derived from balances + symbol (quote currency preferred).
> It must be the symbol's **base or quote** currency — cross-currency settlement (account ≠ base ≠ quote) is not supported in V1, and a scenario that sets an incompatible currency is marked invalid.
> In **spot** mode the account currency is always the **quote** currency: a base value is normalized
> to quote (with a warning), because spot P&L settles in the quote currency while a base-denominated
> account would mix units (gross in base, fees in quote).

**Override Log:**
```
⚠️  Parameter overrides in scenario 'USDJPY_window_02':
   └─ trade_simulator_config.balances: {'EUR': 10000} → {'JPY': 50000}
```

#### An order's latency

`inbound_latency_min_ms` and `inbound_latency_max_ms` are the range an order's latency is drawn
from — seeded, one draw for each order and each close; a modify or a cancel takes 1 ms. The order
fills at the instant it comes due, at the prices standing then
([Pending Orders](architecture/pending_order_architecture.md)). **The least a run accepts is 1 ms,
and the greatest may not be below the least.** Live, every order travels to the venue; an order
sent with no latency would fill at the very price its decision saw, which no session can do. A
scenario set asking for less, at any level of the cascade, refuses to load before a scenario runs,
and the message names the scenario, the key, the value and the reason:

```
Type error in trade_simulator_config[eurusd_week_01]: 1 validation error for TradeSimulatorDefaults
  Value error, inbound_latency_min_ms is 0 — an order's latency is at least 1 ms: live, every order
  travels to the venue, and an order sent with none would fill at the very price its decision saw
```

**Why not zero, when established backtesters start there?** Their default follows the time grid
they work on:

| System | What an order waits for by default |
|---|---|
| QuantConnect LEAN | Nothing: "If your algorithm places a market order at 10 AM, it fills at 10 AM", at the most recent tick or the bar's close. An order whose latest data is more than a bar old waits for the next bar ([Immediate Model](https://www.quantconnect.com/docs/v2/writing-algorithms/reality-modeling/trade-fills/supported-models/immediate-model), [stale fills](https://www.quantconnect.com/docs/v2/writing-algorithms/reality-modeling/trade-fills/key-concepts)) |
| nautilus_trader | Nothing, unless the venue is given a latency model; with one, "a LatencyModel places each command in the venue's inflight queue with an arrival timestamp", and the command waits there until it is due ([execution flow](https://nautilustrader.io/docs/nightly/concepts/backtesting/execution-flow/)) |
| hftbacktest | A modelled latency: constant, interpolated from order latencies measured at the venue, or derived from the feed's latency — "Latency is an important factor that you need to take into account when you backtest your HFT strategy" ([latency models](https://hftbacktest.readthedocs.io/en/latest/latency_models.html)) |
| Bar-based systems | One bar: a decision taken on a bar's close is sent "next bar at market", the convention of the strategy code in Kevin Davey's *Building Winning Algorithmic Trading Systems* |

On minute or daily bars a millisecond lies below what the data can show: the delay that matters
there is a whole bar, and a fill model without latency loses nothing a bar could resolve. This
project replays ticks by their recorded arrival, to the millisecond, so an order's latency lies
inside what the data resolves and decides the price the order fills at. That places it beside
hftbacktest, which works on the same grid, rather than beside a bar-based default: the difference
from LEAN's default follows from the data, not from a disagreement with it. In one point this
project is stricter than all of them — they accept zero, a run here refuses it. That is a
deliberate choice, not established practice: comparing a backtest with a live session is what a
backtest here is for, and no live order arrives without latency.

---

### 5. `stress_test_config` (Per-Parameter Merge)

Stress testing configuration cascades individually, allowing injection testing on specific scenarios only.

**Global:**
```json
"stress_test_config": {
  "reject_open_order": {
    "enabled": true,
    "seed": 999,
    "probability": 0.3
  }
}
```

**Scenario Override:**
```json
"stress_test_config": {
  "reject_open_order": {
    "seed": 1,
    "probability": 1.0
  }
}
```

**Result (Merged):**
```json
"stress_test_config": {
  "reject_open_order": {
    "enabled": true,    // ← FROM GLOBAL
    "seed": 1,          // ← FROM SCENARIO
    "probability": 1.0  // ← FROM SCENARIO
  }
}
```

See [stress_test.md](stress_test.md) for full documentation.

---

### 6. `order_guard` (Per-Parameter Merge)

Order guard configuration cascades individually.

**Global:**
```json
"order_guard": {
  "cooldown_seconds": 30.0,
  "max_consecutive_rejections": 3
}
```

**Scenario Override:**
```json
"order_guard": {
  "cooldown_seconds": 5.0
}
```

**Result (Merged):**
```json
"order_guard": {
  "cooldown_seconds": 5.0,             // ← FROM SCENARIO
  "max_consecutive_rejections": 3      // ← FROM GLOBAL
}
```

---

## 🧬 Variants — a File Derived from a Scenario Set

A run often wants a scenario set as it is with one thing changed: its strategy parameters over a
grid, or its scenarios under a stress test. A copy of the set does that, and then two files drift
apart while nothing records which one the copy came from. A **variant** names its base set instead
and changes only the sections its kind allows; everything else is read from the base.

| Kind (`variant_kind`) | Changes | Run with |
|---|---|---|
| `sweep` — a sweep spec, which declares no kind | `strategy_config`: one grid value per combination | `optimization_cli.py run` — see [parameter_optimization_system.md](architecture/parameter_optimization_system.md) |
| `stress_variant` | `stress_test_config`: laid over every scenario | the scenario-set run, given the variant file |

A stress variant:

```json
{
  "base_scenario_set": "my_eurusd_set.json",
  "variant_kind": "stress_variant",
  "description": "The base under a venue that refuses a third of the opens.",
  "stress_test_config": {
    "reject_open_order": { "enabled": true, "probability": 0.33 }
  }
}
```

It runs like any scenario set, `strategy_runner_cli.py run my_eurusd_set_stress.json`. A shipped
example is `configs/scenario_sets/eurusd_3_windows_reference_stress_variant.json`, a stress
variant of the reference set.

**How it is laid over the base.** The base is loaded and cascaded as it stands. Then the variant's
`stress_test_config` is merged into every scenario's, key by key, and wins — over the base's global
block and over a scenario's own block alike, the way a sweep's grid value wins over both. A key the
variant does not name keeps the base's value: a scenario that sets `seed: 7` keeps it under the
variant above.

**What the run records.** The run is named by the variant file: its run directory and its
`config_snapshot` are the variant's. Its source is the variant and its base **together**: the
run-config store freezes the variant file with the base's content embedded under
`base_scenario_set_content`, and `config_id` is the id of that pair. Two runs with one `config_id`
ran the same variant over the same base, and an edited base moves the id even where the variant
file did not change. The store's row for it carries the base's `param_hash` and `scope_hash`, since
a stress variant changes neither what the strategy decides nor which data runs, so the history of
the variant file reads the same way a set's does. Its `run_purpose` is the base's. Its rendered
document (`rendered_config_id`) carries a `variant` block naming the base by file name and
by the two ids a backtest of the base records, `base_config_id` and `base_rendered_config_id`. Both
are frozen in the run-config store when the variant is loaded — the load line in the console names
both — so the record still names the base after its file changes. A set run as it is carries no `variant` block, and its rendered id is what
it always was.

**What is refused**, at load, before anything runs:
- a section the kind does not allow — a stress variant that sets `strategy_config`;
- a base that is itself a variant — a stress variant, a sweep spec, or any file naming a base. One level only, so the one base
  a run records covers its whole lineage; overlay tools such as Kustomize allow chains, and this
  project deliberately does not;
- a base that is missing, or a file that is no scenario set;
- a `variant_kind` nobody declared, and a misspelt key or a value of the wrong shape at the top level or
  in the stress block — a
  file that names a base and declares no `variant_kind` reads as a sweep spec, and the refusal says how
  a stress variant declares its kind;
- a sweep spec given to the scenario-set run, and a variant given to a Profile Run, which reads its
  global block from a scenario set and is given the base instead.

**Where it shows.** The configuration directory lists a stress variant beside the scenario sets, with its
base's scenarios, and says there what of this list applies to it, before anybody starts it — see
[What a file shows before a run](#-what-a-file-shows-before-a-run). A sweep spec is no row: it starts many
runs, and each counts on its base.

---

## ⛔ What a File Shows Before a Run

A misspelt key is cheap to mend before a run and expensive after a night of them. So what ONE file
shows by itself is said where the file is listed: `config_directory_cli.py list` and `show`, and the
`config_conflicts` of a row in the API ([directory](consumer/directory.md)). The loaders ask the same
functions, in `python/framework/validators/config_file_validator.py`, so nothing is refused in the list
that a run accepts.

| Checked where the file is listed | Found only by loading it |
|---|---|
| a key nobody reads, at any depth of the file's own sections — a scenario's entry and one event of a stress test included | a missing field |
| a section that is no object | a value of the wrong type |
| a stress variant's kind, its sections and its base | a typing error in `app_config.json` |
| `features_beyond_venue` | a strategy parameter — checked at the start of a batch |

So a file without a conflict is not promised to start. `strategy_runner_cli.py validate` loads every
scenario set the way a run does and names what is left; it writes no record, for a variant's base
either.

**A scenario's own entry is held to its keys too.** `"stress_test_confg": {…}` in an entry is refused,
because the scenario would otherwise run without its stress test and nothing would say so. A scenario with `"enabled": false` is not
read, so nothing in it is judged. `strategy_config` is left out: its keys belong to the components, which
check them against their own schemas at the start of a batch.

---

## ❌ Non-Cascading Parameters

These parameters are **scenario-specific only** - no inheritance:

### Top-Level Scenario Properties

```json
{
  "scenario_name": "EURUSD_window_02", // Scenario-specific
  "symbol": "EURUSD",                  // Scenario-specific
  "start_date": "2025-09-19",          // Scenario-specific
  "end_date": "2025-09-21",            // Scenario-specific
  "max_ticks": 4000,                   // Scenario-specific
  "enabled": true,                     // Scenario-specific
  "warmup_from_run": "20261124_000501_ab12cd34", // start from that run's recorded warmup (#512)
  "broker_config_document": "3f1d…"   // trade with that frozen broker configuration (#512)
}
```

**These are NOT overrides** - they define what the scenario tests!

The last two are what a backtest of a live session's window reads instead of the archive's
warmup and the broker's configuration file; the comparison of a session with its backtest writes
them, and a hand-written set rarely needs them. `warmup_from_run` names a run that recorded
`io/warmup_history.json` for the scenario's symbol, and the scenario starts from exactly those bars
([Warmup History](architecture/warmup_history.md)). `broker_config_document` names a
`broker_config_id` in the run-config store, and every scenario of that broker in the set must name
the same one: a run trades one configuration per broker (`broker_config_sources_differ`).

### Set-Level Declarations

The set's own top level says what the set IS. None of it cascades, and every key there is checked:
a key the loader does not know is refused, so a misspelt one cannot silently read as absent.

```json
{
  "scenario_set_name": "report_coverage_reference", // the set's name — its run name
  "run_purpose": "fixture",                         // what its runs are FOR (#576)
  "features_beyond_venue": ["stop_loss"],            // order features its venue's API need not hold (#625)
  "description": "Every report state in one run.",  // why the set exists, Markdown allowed
  "version": "1.0",                                 // generator provenance
  "created": "2026-10-08",                          // generator provenance
  "robustness": { ... },                            // set-wide robustness mode
  "global": { ... },
  "scenarios": [ ... ]
}
```

`run_purpose` is `regular` (the default when omitted), `fixture` or `certificate`, and it is
stamped on every run the set starts. Every set a test runs — everything in
`configs/scenario_sets/backtesting/` and `tests/fixtures/` — declares `fixture`, and the test
session refuses a run whose set does not. A set of your own — in a user algo directory or in
`user_configs/` — declares none: it always runs as `regular`, and a declaration there is refused.
See [Run Kinds](consumer/run-kinds.md).

---

### Strategy Config Architecture

```json
"strategy_config": {
  "decision_logic_type": "CORE/aggressive_trend",  // Global only
  "worker_instances": {                            // Global only
    "rsi_fast": "CORE/rsi",
    "bollinger_main": "CORE/bollinger"
  }
}
```

**These cannot be overridden per scenario** - they define the strategy architecture! The
`worker_instances` dict determines which workers exist and their types. Scenarios can only modify
parameters of these instances via the `workers` section, not change the architecture itself.

**Why?** Because the DecisionLogic's `get_required_workers()` method declares a fixed contract. Changing which workers exist would break this contract.

---

### App Config Settings

```json
// app_config.json
{
  "console_logging": {
    "log_level": "INFO"                  // App-wide setting
  }
}
```

**These are NOT part of scenario cascade** - they control application behavior!

---

## 🔍 What a Run Shows at Its Start

A value set in one file over a value another file set is easy to miss: the scenario set's `global`
block repeats a shipped default, a scenario changes one value of `global`, the workspace copy of
`app_config.json` changes a shipped default. So every run logs, at its start, one line per such
value — its path, its value, the layer that set it, and what it overrides or that it repeats it:

```
🔀 Every scenario of the set (4) — values a file layer sets over a layer below:
   execution_config.parallel_workers  false  ← the scenario set's global block  repeats app_config.json as shipped
   trade_simulator_config.balances    {"USD":10000}  ← the scenario set's global block  overrides app_config.json as shipped ({})
🔀 Scenario 'EURUSD_window_02' — values a file layer sets over a layer below:
   strategy_config.decision_logic_config.min_confidence  0.8  ← the scenario  overrides the scenario set's global block (0.6)
```

- **A backtest** logs it into its global log: first what every scenario shares, then what each
  scenario sets on its own, then each broker's entry where the workspace copy of
  `market_config.json` changes it. A sweep logs its base once; its combinations differ only in their
  grid values, which the sweep prints itself.
- **An AutoTrader session** logs it into its session log: its profile over the `app_config.json`
  defaults, and its broker's entry.
- **A repeat is a note, never an error.** Repeating a lower layer can be deliberate — pinning a value
  against a later change of the shipped default — so the line says so and the run goes on.
- **Not shown:** a value over a model's or a strategy parameter's own default (`app_config.json`
  mirrors every default, so each would read as a repeat), and a value written outside a merge — a
  sweep's grid value, a generated window, what the start resolves, a command-line flag. Loading a
  set without running it — to validate it, list it or pair it with a session — shows nothing.

What each merge step replaced is kept beside the layer map (`LayeredValues.replaced`): the value and
the layer directly below the one that won. The display reads it; nothing else decides on it.

**Every value, on request.** `config_directory_cli.py layers <file> [--scenario <name>]` lists every
value of a scenario set or a profile without a run — defaults included, each with its layer and the
same note where a file overrides or repeats another: the values a run of the file would record in its
layer document. See the [CLI guide](cli_tools_guide.md#-show-configuration-layers--every-value-and-the-layer-that-set-it).

---

## 📚 Examples

### Example 1: Testing Different RSI Periods

**Use Case:** Test strategy with fast RSI (period 5) vs standard RSI (period 14)

**Config:**
```json
{
  "global": {
    "strategy_config": {
      "decision_logic_type": "CORE/aggressive_trend",
      "worker_instances": {
        "rsi_fast": "CORE/rsi",
        "bollinger_main": "CORE/bollinger"
      },
      "workers": {
        "rsi_fast": {
          "periods": { "M5": 14 }
        },
        "bollinger_main": {
          "periods": { "M5": 20 },
          "deviation": 2.0
        }
      }
    }
  },
  "scenarios": [
    {
      "scenario_name": "RSI_Fast_Period5",
      "symbol": "EURUSD",
      "start_date": "2025-09-23",
      "end_date": "2025-09-24",
      "strategy_config": {
        "workers": {
          "rsi_fast": {
            "periods": { "M5": 5 }
          }
        }
      }
    },
    {
      "scenario_name": "RSI_Standard_Period14",
      "symbol": "EURUSD",
      "start_date": "2025-09-23",
      "end_date": "2025-09-24",
      "strategy_config": {}  // Uses global (periods: {"M5": 14})
    },
    {
      "scenario_name": "RSI_Slow_Period21",
      "symbol": "EURUSD",
      "start_date": "2025-09-23",
      "end_date": "2025-09-24",
      "strategy_config": {
        "workers": {
          "rsi_fast": {
            "periods": { "M5": 21 }
          }
        }
      }
    }
  ]
}
```

**Result:** 3 scenarios testing different RSI periods. All other parameters (timeframe, Bollinger settings) are inherited from global!

---

### Example 2: Sequential vs Parallel Testing

**Use Case:** Test same strategy with parallel ON and OFF to measure performance impact

**Config:**
```json
{
  "global": {
    "execution_config": {
      "parallel_workers": true,
      "worker_parallel_threshold_ms": 1.0,
      "adaptive_parallelization": true
    }
  },
  "scenarios": [
    {
      "scenario_name": "Parallel_Enabled",
      "symbol": "EURUSD",
      "start_date": "2025-09-23",
      "end_date": "2025-09-24",
      "execution_config": {}  // Uses global (parallel: true)
    },
    {
      "scenario_name": "Sequential_Only",
      "symbol": "EURUSD",
      "start_date": "2025-09-23",
      "end_date": "2025-09-24",
      "execution_config": {
        "parallel_workers": false
      }
    }
  ]
}
```

**Result:** Compare performance with/without parallelization. All other execution settings (thresholds, logging) inherited!

---

### Example 3: Multi-Balance Testing

**Use Case:** Test strategy performance across different account sizes

**Config:**
```json
{
  "global": {
    "trade_simulator_config": {
      "balances": { "EUR": 10000 }
    }
  },
  "scenarios": [
    {
      "scenario_name": "Micro_Account_1K",
      "symbol": "EURUSD",
      "start_date": "2025-09-23",
      "end_date": "2025-09-24",
      "trade_simulator_config": {
        "balances": { "EUR": 1000 }
      }
    },
    {
      "scenario_name": "Small_Account_5K",
      "symbol": "EURUSD",
      "start_date": "2025-09-23",
      "end_date": "2025-09-24",
      "trade_simulator_config": {
        "balances": { "EUR": 5000 }
      }
    },
    {
      "scenario_name": "Standard_Account_10K",
      "symbol": "EURUSD",
      "start_date": "2025-09-23",
      "end_date": "2025-09-24",
      "trade_simulator_config": {}  // Uses global balances (EUR: 10000)
    },
    {
      "scenario_name": "Large_Account_50K",
      "symbol": "EURUSD",
      "start_date": "2025-09-23",
      "end_date": "2025-09-24",
      "trade_simulator_config": {
        "balances": { "EUR": 50000 }
      }
    }
  ]
}
```

**Result:** Test if strategy scales across account sizes. Broker config is inherited, `balances` is atomically replaced per scenario.

---

## 💡 Best Practices

### 1. **Use Global for Common Settings**
```json
// ✅ GOOD - Define once
"global": {
  "strategy_config": {
    "worker_instances": {
      "rsi_fast": "CORE/rsi"
    },
    "workers": {
      "rsi_fast": {
        "periods": { "M5": 14 }
      }
    }
  }
}

// ❌ BAD - Repeat in every scenario
"scenarios": [
  {"scenario_name": "S1", "strategy_config": {"workers": {"rsi_fast": {...}}}},
  {"scenario_name": "S2", "strategy_config": {"workers": {"rsi_fast": {...}}}},
  {"scenario_name": "S3", "strategy_config": {"workers": {"rsi_fast": {...}}}}
]
```

---

### 2. **Override Only What Changes**
```json
// ✅ GOOD - Only override deviation
"strategy_config": {
  "workers": {
    "bollinger_main": {
      "deviation": 2.5
    }
  }
}

// ❌ BAD - Repeat entire config
"strategy_config": {
  "workers": {
    "bollinger_main": {
      "periods": { "M5": 20 },  // ← Unnecessary! Same as global
      "deviation": 2.5
    }
  }
}
```

---

### 3. **Use Empty Objects for "Use Global"**
```json
// ✅ GOOD - Explicit "no overrides"
"execution_config": {}

// ❌ BAD - Omitting key (unclear if intentional)
// "execution_config" not present in JSON
```

---

### 4. **Read What the Run Shows at Its Start**
The lines a run logs at its start name every value one file sets over another, and every repeat
(see [What a Run Shows at Its Start](#-what-a-run-shows-at-its-start)).

**Benefit:** Catch unintentional overrides, understand parameter flow!

---

### 5. **Use Descriptive Instance Names**
```json
// ✅ GOOD - Self-documenting names
"worker_instances": {
  "rsi_fast": "CORE/rsi",      // Period 5, M1
  "rsi_slow": "CORE/rsi",      // Period 21, M5
  "bollinger_tight": "CORE/bollinger",  // deviation 1.0
  "bollinger_wide": "CORE/bollinger"    // deviation 3.5
}

// ❌ BAD - Generic names
"worker_instances": {
  "rsi1": "CORE/rsi",
  "rsi2": "CORE/rsi",
  "env1": "CORE/bollinger",
  "env2": "CORE/bollinger"
}
```

---

### 6. **Document Override Intent**
```json
{
  "scenario_name": "EURUSD_ScalpingTest",
  "strategy_config": {
    "workers": {
      "rsi_fast": {
        "periods": { "M5": 5 }  // Faster RSI for scalping
      }
    }
  }
}
```

---

### 7. **Keep Architecture Global**
```json
// ✅ GOOD - Architecture in global
"global": {
  "strategy_config": {
    "decision_logic_type": "CORE/aggressive_trend",
    "worker_instances": {
      "rsi_fast": "CORE/rsi",
      "bollinger_main": "CORE/bollinger"
    }
  }
}

// ❌ BAD - Cannot override architecture per scenario
"scenarios": [
  {
    "strategy_config": {
      "worker_instances": {  // ❌ This won't work!
        "macd": "CORE/macd"  // ❌ Cannot add new workers
      }
    }
  }
]
```

**Why?** DecisionLogic declares required workers via `get_required_workers()`. This contract is fixed and cannot change per scenario.

---

### 8. **Explain a File with a Comment**

JSON has no comments, so a key that begins with `_comment` stands in for one. Every object of a scenario
set, a profile or a sweep spec may carry it, at any depth:

```json
"execution_config": {
  "_comment": "Two seconds, to see whether the strategy needs the finer cadence.",
  "heartbeat_interval_ms": 2000
}
```

A comment is no value. It is dropped where the file is read, so it is in no rendered configuration, names
no layer and moves neither `rendered_config_id` nor `param_hash`. The file itself is recorded as it was
written: the frozen copy keeps the comment, and editing one moves the file's own `config_id`.

Runs recorded before this rule kept the comments their file carried. A file with one therefore names a new
rendered document once, on its first run afterwards, although nothing it runs with has changed. Where the
comment stands in `strategy_config`, `param_hash` moves once too, and a deployment's history marks a strategy
change at that session. An old run keeps the values it recorded; the rows of the run-config index, which describe
the files, are recomputed.

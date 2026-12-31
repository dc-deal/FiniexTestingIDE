# Parameter Optimization System

Grid search over a strategy's parameters: run a base scenario set across a **grid of parameter
values**, record one result per combination in a persistent ledger, and rank the combinations by a
configurable objective. This is the systematic alternative to hand-editing one config, running it,
and eyeballing the result.

It mirrors the institutional pattern — QuantConnect/LEAN *Optimization* (a separate spec referencing
the algo + a parameter range), Backtrader `optstrategy`, vectorbt parameter grids, NautilusTrader's
list-of-configs + external optimizer. All rank over one flat metrics object per run; here that object
is the `RunSummary` from the [reporting pipeline](reporting_pipeline.md).

> A sweep is **N batches** — the execution pipeline is unchanged (see
> [Process Execution Guide](../process_execution_guide.md)). Only the orchestration on top
> and the cross-run ledger are new. Today each batch reloads its ticks; the mountable prepare/execute
> seam (#417) lets a sweep prepare the data once and reuse it across all combinations (#419), since the
> data identity is constant across a grid that varies only `strategy_config`.

---

## The flow — producer → ledger → consumer

```
OptimizationRunner                RunResultsLedger                optimization_cli report
  expand grid → N combos    ──►   runs/ledger/         ──►   rank + sensitivity
  run each as one batch           (1 parquet fragment/run)        "which combination wins?"
  (each self-records)             leading key: param_hash
```

Three decoupled stages — and the same split #31 (parameter discovery) builds on later:

1. **Combination generator** — `grid_expander.py` (Cartesian product, deterministic order). This is
   the pluggable seam: #32 adds random / Bayesian / genetic generators with the same
   `grid → List[combo]` contract.
2. **Runner** — `optimization_runner.py` runs each combination as a normal batch; every run appends
   its KPIs to the ledger. The runner collects nothing in memory.
3. **Analyzer** — `optimization_analysis.py` reads the ledger and computes ranking + sensitivity
   (pure calculation, no verdicts — an analyzer, not a validator).

---

## The sweep spec (`configs/sweeps/<name>.json`)

A spec references a base scenario set and declares the grid. Each grid entry is a **dotted path** to a
strategy parameter mapped to its candidate values:

- `decision_logic_config.<param>` → a decision-logic parameter
- `workers.<instance>.<param>` → a worker parameter (instance name from `worker_instances`)

Nested sub-parameters are addressable too (`decision_logic_config.<param>.<sub>…`,
`workers.<instance>.<param>.<sub>…`) — e.g. `workers.macd_main.periods.M5` sweeps one timeframe's period.
A nested path that changes a worker's bar lookback shifts the **warmup window** (and thus the data
identity), so those combinations reload instead of reusing the mount (#419 cold fallback).

```json
{
  "base_scenario_set": "cautious_macd_sandbox.json",
  "objective": "net_pnl",
  "maximize": true,
  "grid": {
    "decision_logic_config.sl_pips": [100, 150],
    "decision_logic_config.tp_pips": [200, 300],
    "workers.bollinger_main.deviation": [2, 3]
  }
}
```

| Field | Meaning |
|---|---|
| `base_scenario_set` | the scenario set the grid varies (resolved like any set: path → user algo dirs → `configs/scenario_sets/`). A sweep is a *variant* of it, so the base must be a scenario set — a stress variant or another sweep spec is refused before anything runs ([Variants](../config_cascade_guide.md#-variants--a-file-derived-from-a-scenario-set)) |
| `grid` | dotted path → list of candidate values; expands to the Cartesian product |
| `objective` | `RunSummary` currency KPI to rank by (default `net_pnl`). Must be a number a run cannot leave undefined — see below; `total_final_equity` ranks by what the accounts hold at the end |
| `objective_currency` | required only when a run produces more than one account currency |
| `maximize` | rank direction (set `false` e.g. for `max_drawdown`) |

**Not every KPI can be an objective.** A ranking needs a total order, and a KPI that may be
undefined does not give one: the comparison against `None` raises, and there is no honest position
in a best-first list for "not measured". `rank()` therefore rejects any `RunResultRow` field whose
type admits `None` — today `profit_factor` (undefined without a losing trade), `avg_win_r` /
`avg_loss_r` (empty R subset) and `signal_fresh_ratio` (no SIGNAL worker), plus the provenance
fields. The exclusion is derived from the model, so a KPI widened to optional later is covered
without a code change here. Rank by `net_pnl` instead; the ledger still records
`profit_factor` for every run, so it stays available as a *reported* figure — it just cannot order
the list. See the `None`-never-a-sentinel rule in
[Reporting Pipeline](reporting_pipeline.md).

The rule cuts both ways, and this is the part to remember before widening a KPI: a field widened to
optional drops out of the rankable set unless the ledger declares its empty cell *unmeasured*
(its `null_meaning` in the figure catalog). `expectancy` is declared so: a run whose trades have no R, as with a logic
keeping its own exits, is left out of the ranking and counted in `unranked`, so a sweep over such a
logic ranks nothing by it. That is why `net_pnl` is the default. An R for own exits is #618's.

**The end equity ranks through a run-level total (#32-E).** `final_equity` is one account's
reading, so it is null on a combination of several scenarios and refused as an objective. The run
therefore writes `total_final_equity` — its accounts' closing equities summed per currency — beside
`total_initial_balance` on every ledger row, and a sweep ranks by that. It is not `net_pnl` under
another name: since nothing is force-closed at a run's end (#492), the end equity includes what is
still open. Both columns repeat one run-level value on each row, so they declare their empty cell
*unmeasured* although they are no figure of their own kind — a row from before the columns, or a
session still running. A field that is not a number at all — a name, a flag, a structure — is
refused as an objective too.

**Validation — structural fail-fast, parameter errors per-combination:** before any batch runs,
`sweep_grid_validator.py` checks the objective by the ranking's own rule — one it would refuse
stops the sweep before its first combination, rather than leaving every combination run and the
sweep unrankable at its end — and the grid **structurally only** — every dotted path must have a valid
shape (`decision_logic_config.<param>[.<sub>…]` or `workers.<instance>.<param>[.<sub>…]`) and a non-empty value list; a
malformed path or empty list is a spec typo affecting all combinations → abort early. Parameter
**existence / range / type** are NOT checked here: the grid only writes values into each combination's
`strategy_config`, and the run validates them in **Phase 0** (`ScenarioValidator.validate_scenario_parameters`,
against each component's `get_parameter_schema()` — type, range, required, AND unknown keys). An invalid
combination is marked invalid there, excluded from execution, and recorded as an **error-flagged ledger
row** that is excluded from the ranking (a config error fails its own scenario, never the whole
batch). Other combinations keep running. (Strategy parameters are not Pydantic-typed by design — the
per-component schema is their type system; lifting the check into Phase 0 means every run — not just
sweeps — rejects a typo'd parameter instead of silently ignoring it.)

**How a combination is built:** the base config is loaded once; per combination it is deep-copied and
each grid value is written into every scenario's `strategy_config` (in-memory, no temp files; the base
is never mutated). The scenario set name is tagged per combination (`__<sweep_id>_c<idx>`) so each
combination gets a unique run directory.

### What a sweep directory holds

One directory per combination, and the sweep's own two artifacts — nothing else. The store
catalog registers the directory as the sweep store and declares both files (#621):

```
runs/simulation/sweeps/<sweep_id>/
├── mount_build.log                     the shared data load, performed ONCE
├── ranked.csv                          the ranking, written by `report <sweep_id>`
├── <set>__<sweep_id>_c000/<run_id>/    one combination
├── <set>__<sweep_id>_c001/<run_id>/
└── …
```

**A combination is a RUN; the sweep is not.** Each combination writes its own `header.json` with
`run_type: simulation` and `parent_id` set to the sweep id (#475) — a sweep is not a run TYPE, it
is a parent. The combination therefore answers every report route exactly like a standalone run — measured on the consumer side: all fourteen routes return identical field sets. The sweep
itself has no header and never will: it is DEFINED by the runs that name it as parent, which is
why `/api/v1/sweeps` is derived from the ledger rather than from a sweep object. What a sweep adds
is the level ABOVE the report — the ranking — and `parent_id` makes it reachable from below
without asking `/sweeps` first.

The same field carries the day records of #476, and the two must not be reasoned about alike:
a sweep's children are ALTERNATIVES, contemporaneous and comparable, and ranking them is the point;
a session's day records are a SEQUENCE, consecutive slices of one run, where a timeline is what you
want and a ranking would mean nothing.

`mount_build.log` is where the #419 mount build writes: the data window, the tick count, the
warmup bars and the broker configuration every combination then reuses. It is sweep-level output
and lives at sweep level — deliberately, because it used to be written through a `ScenarioSet`
built only to produce the mount, and constructing one opens a run directory as a side effect. That
left a directory shaped like a run in which no run had happened, indistinguishable in the API's
index from a legitimate log-only session. `ScenarioSet(..., mount_only=True)` writes the record
flat and opens no run directory; the count of child directories is pinned by
`tests/simulation/optimization/test_sweep_directory_shape.py`.

---

## The Run Results Ledger (`runs/ledger/`)

A persistent, accumulating store — **every** run appends to it (sim batch + AutoTrader session, #403 · 5.a),
not only sweeps — so it doubles as a complete run history. It is a flat directory with **one parquet fragment per run**
(`<scenario_set>_<run_id>.parquet`); parquet is immutable, so one file per run is the lock-free append.
Read the whole directory back as one table.

- **Home:** `runs/ledger/` (path from `app_config.json::paths.run_ledger`). A RECORD store beside the runs it records (#486), not
  `logs/` — the ledger survives log cleanup. Gitignored (generated runtime data).
- **No partition by config name** — all identity (`param_hash`, `sweep_id`, `scenario_set_name`,
  `decision_logic_type`, …) is **columns**, never folder structure. The leading key for ranking is
  the logical `param_hash`; filter by any column.
- **Row grain:** one per booking period (#537) — run × account currency × unit × period, the
  ledger's row key — each carrying the run's provenance. A run that booked no periods writes one
  row per `RunSummary` currency instead, and a run that produced nothing the one figureless
  `status='error'` row described below. A reader wanting one row per run folds the periods.
- **`status` is a FLAG on the row, not a reason to empty it.** A run that errored still writes its
  figures; `status='error'` and the `error` column travel beside them, and the ranking excludes the
  row on that column. Only a run that produced NOTHING — no currencies at all, e.g. a combination
  rejected at validation before it ever ran — writes the one figureless `status='error'` row, its
  figure columns empty rather than zero, because nothing was measured. The
  distinction matters because an AutoTrader session has exactly one unit: any uncaught exception,
  including one in the shutdown path, marks the whole session failed, and zeroing its KPIs discarded
  real money figures (measured: a field-study session whose own artifact recorded a final equity of
  71.97 USD had 0 in the ledger).
- **A missing column reads as `None`, never as a measured zero.** Every KPI a fragment may predate
  is `| None` on the typed row, so "nobody wrote this down" stays distinguishable from "this was
  measured and it was zero".
- **Read is schema-evolution safe:** fragments are read individually and unioned (then reindexed to the
  canonical columns), so adding a column later does not strip it from older fragments' siblings.
- **The row records how many candidates it beat.** `trial_count` is the size of the search this run
  belonged to — 1 for a run nobody swept, which is a statement rather than a placeholder and must
  not be confused with the `None` an older fragment answers. It is written because it cannot be
  recovered afterwards: it describes the SEARCH, not any run in it, and a search leaves no other
  trace once it is over. It is the missing input to the Deflated Sharpe Ratio, which discounts a
  result by how many attempts produced it — a combination picked as the best of 500 grid points is not
  the evidence one picked out of 5 is. How many of those candidates actually reached the ledger is
  countable from the rows sharing the `sweep_id`, so the pair also says whether the search finished.
- **A row can outlive its records, and it says so.** `records_pruned_at` is stamped when a prune
  removes that run's directory. The figures stay; what the stamp withdraws is the claim that they
  can still be checked against the entries they came from. Empty means no prune took them — not
  that they are there, which is a different question and is answered by
  `run_index_cli.py status`.

**A ranking FOLDS the booking periods first.** Since #537 a run writes one row per booking
period, so a combination contributes several — measured, a simulation scenario averages 3.4 days,
which turns a 500-combination sweep into about 1700 rows. `_scope` (shared by `rank` and
`sensitivity`) calls `aggregate_ledger_rows` before anything sorts, folding by each column's
declared reduction: the rates from their summed components, the drawdown trio from the row that
won it. Without it the top ten would be the ten best DAYS rather than the ten best parameter
sets. No aggregate row is stored beside the periods — it is derived on read, so it cannot drift
from what it summarises.

**Columns:** `param_hash` (leading) · `status` (`ok`/`error`) · `error` · `run_id` · `run_timestamp` ·
`sweep_id` · `sweep_params` · `scenario_set_name` · `git_commit` / `git_branch` / `git_dirty` ·
`code_stand` (a session's code per repository, empty on a backtest) ·
`decision_logic_type` · `decision_version` · `worker_versions` · `strategy_config_json` (full resolved
strategy_config) · `symbols` · `data_broker_type` · `currency` · the `RunSummary` KPIs (`net_pnl`,
`expectancy`, `profit_factor`, `win_rate`, `max_drawdown`, trade / order counts …) · `signal_fresh_ratio` ·
`trial_count` · `records_pruned_at` · `run_outcome` · `error_count` · `warning_count` ·
`log_warning_count`.
Typed read: `read_rows() -> List[RunResultRow]` (the JSON columns parsed; what the analysis + API consume).

`run_outcome` and the three counts say how the run ended and what its warnings-errors channels held,
taken at its close from the outcome the report counted once for both pipelines — so the run list can
say whether a run is worth opening without opening it. They are one value per run, repeated on each of
its rows, and fold by identity: across runs a combined row has no single outcome, and summing a count
every period row repeats would multiply it. None on a row written before the columns existed means
not recorded, never a clean run.

`signal_fresh_ratio` (#433) is the run's weakest SIGNAL channel — the share of ticks whose signal was
fresh, minimum over all scenarios; empty when no SIGNAL worker ran. It is not a KPI to rank by but the
**comparability marker** next to the KPIs: two rows produced at different fresh ratios were effectively
tested on different data, which matters exactly where a ranking is most tempting (a sweep over
`max_staleness_minutes`, or a multi-window robustness pass whose windows cross a producer outage).

**Provenance** (`run_provenance_builder.py`): `param_hash = generate_config_fingerprint(strategy_config)`
(decision + all workers + type strings — the leading key); `profile_hash` fingerprints the run's
operational half — for a backtest the merged execution and trade-simulator blocks, for a session the
profile's safety, order-guard, execution and tick-source settings. Commit, branch, component versions
and `git_dirty` are READ from the run header's code identity, captured at the run's start, instead of
being resolved a second time — only commit and branch fall back to the process's own git read, for
a header that carries no code identity; `git_dirty` covers every repository a component came from,
and an unknown state reads as dirty (see
[Run Origin and Code Identity](run_origin_and_code_identity.md#who-reads-it), #551). Never crashes
the report. `param_hash` covers strategy parameters ONLY — the account and the data window are not
folded into it (so "same strategy, different balance" is not seen as a different parameter set); a
backtest's balances are part of its `profile_hash`. A row holds the strategy
configuration (`strategy_config_json`) and the two hashes, not the whole configuration: that is the
frozen copy the run's header names by `config_id` — for a sweep combination the base set, while the
strategy it actually ran is the row's `strategy_config_json`. The row does not carry the id, so once
a prune has removed the run directory (`records_pruned_at`, above), nothing names the configuration
that run was given.

---

## Ranking + sensitivity

`optimization_cli.py report <sweep_id>` reads the sweep's ledger rows and prints:

- **Best combinations** — ordered by the objective (stable tie-break by `run_id`, so two runs of the
  same grid + data give the same ranking → pairs with the determinism gate #368). Writes the ranked
  table to the sweep's own directory, `<run_logs.simulation>/sweeps/<sweep_id>/ranked.csv`, beside the combination runs it ranks. **Error rows are excluded** (the exclusion lives once in
  the analysis `_scope`, so every consumer is safe — no failed run can "win" by doing nothing).
- **Errored combinations** — a warning block lists every `status='error'` combination + its reason
  (e.g. a parameter out of range), so the operator sees what needs fixing. Recorded, not evaluated.
- **Parameter sensitivity** — the **one-factor marginal effect**: per swept parameter, group rows by
  that parameter's level, take the mean objective per level, and report the spread (max − min) as the
  parameter's *influence*, ranked descending. It answers "which knob actually moves the result" — so
  you tune the parameter that matters and fix the noise at its default.

  *Honest limit:* this is OFAT — it ignores interactions and makes no statistical-significance claim.
  It is an indicator, not a verdict. #31 later swaps the spread for a variance / ANOVA importance over
  the same ledger rows (same data, same output shape).

---

## CLI

```bash
# run a sweep (its path, or its file name where only one spec has it)
python python/cli/optimization_cli.py run cautious_macd_grid.json

# list every recorded sweep as a one-liner (start · duration · runs · algo · objective)
python python/cli/optimization_cli.py list

# rank + sensitivity for a finished sweep
python python/cli/optimization_cli.py report sweep_20260621_223000
python python/cli/optimization_cli.py report sweep_20260621_223000 --objective net_pnl --top 5
python python/cli/optimization_cli.py report <sweep_id> --objective max_drawdown --minimize
```

`report` **defaults to the sweep spec's own objective + direction** (recorded in the ledger as
`sweep_objective` / `sweep_maximize`), so `report <sweep_id>` ranks by what the spec declared.
`--objective` / `--minimize` override it; the ledger keeps every KPI, so the same sweep can be
re-ranked by any objective after the fact.

The report header also prints sweep-level provenance from the ledger columns: base config + symbols +
broker, the decision logic + worker versions (ComponentMetadata), the git commit, and the sweep span +
duration (derived from the per-run start timestamps).

Launch entries: `🎛 Optimization: Cautious MACD Grid` (run) and `🧩 Pytest: Parameter Optimization (All)`.

---

## Mount reuse + fail-fast abort (#419)

A sweep varies only `strategy_config`, so every combination shares the **same data identity** (broker ·
symbol · window · warmup · tick budget). The runner therefore **loads the data once** from the base set
(`BatchOrchestrator.build_mount()`) and reuses that `MountPackage` across every combination via
`run(mount=…)` (the #417 seam): each combination only preps its scenarios (broker_type — cheap), validates
its parameters, and executes against the shared data — skipping the ~97.5%-of-warmup reload. A combination
whose grid touches a **warmup-affecting** worker parameter (its data identity then differs) falls back to a
cold reload for that combination, logged.

**Fail-fast abort** — a data-level failure is invariant across every combination, so the sweep stops early
instead of repeating it N times:
- **Data-level (mount build):** if the base data cannot be loaded for any scenario (invalid window /
  missing data), the sweep aborts before any combination runs.
- **OOM villain:** if the *first executed* combination crashes because a worker subprocess was OOM-killed
  (`BrokenProcessPool`; #416's `SubprocessPoolMemoryError` once that lands), the sweep aborts the rest.
- **Strategy-level (per combination):** an out-of-range parameter marks only that combination
  invalid and is recorded as an error ledger row — the sweep keeps going (a config error fails its
  own scenario, as before).

Off-switches (`app_config.json::backtesting.parameter_optimization`, both default **on**): `mount_reuse_enabled`
(off → today's cold per-combination path) and `villain_abort_enabled`.

---

## Scope (v0) and follow-ups

- **In:** grid search with single-load **data-mount reuse** across combinations (#419), the cross-run
  ledger (both pipelines — sim batch + AutoTrader session, #403 · 5.a), objective ranking, one-factor sensitivity.
- **Out (follow-ups):** smarter search (random / Bayesian / genetic) = **#32** (new generators on the
  same seam); walk-forward / out-of-sample splitting = **#367**; variance / ANOVA parameter importance
  + worker-contribution = **#31**; composite / weighted objective; per-symbol ledger rows for regime analysis.

## Tests

`tests/simulation/optimization/` — grid expansion + determinism, dotted-path override + base
immutability, ledger append/read/filter (real `RunSummary` types), ranking + sensitivity on known
rows, grid-validator fail-fast, and the **mount-reuse sweep** (#419: a real warm sweep == the cold path,
data-level abort, OOM-signature detection). Suite doc: `docs/tests/simulation/parameter_optimization_tests.md`.

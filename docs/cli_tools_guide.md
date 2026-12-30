## Overview

FiniexTestingIDE provides a collection of CLI tools for the complete workflow from data import to backtesting. All tools are accessible via VS Code launch configurations or directly from the terminal.

```
┌─────────────────────────────────────────────────────────────────────────────┐
│  WORKFLOW                                                                   │
│                                                                             │
│  TickCollector (MT5) → Import → Discovery → Scenario Generation → Backtest │
│        ↓                 ↓         ↓              ↓                  ↓      │
│    JSON Files      Parquet+Bars  Gaps/ATR      blocks             Results   │
└─────────────────────────────────────────────────────────────────────────────┘
```

### CLI Structure

| CLI | Purpose | Commands |
|-----|---------|----------|
| `data_index_cli.py` | Import & Inspection | import, tick-data-report, inspect |
| `tick_index_cli.py` | Tick Index Management | rebuild, status, file-coverage, files |
| `bar_index_cli.py` | Bar Index Management | rebuild, status, render |
| `run_index_cli.py` | Run Index Management | rebuild, status, prune |
| `run_config_cli.py` | Run Config Store (#538) | list, history, show |
| `config_directory_cli.py` | Every configuration that can start a run (#554) | list, show, layers |
| `store_cli.py` | Every data store and its index (#486) | catalog, entry-members, run-footprint, rebuild |
| `discoveries_cli.py` | Volatility Profiles, Discoveries & Data Coverage | volatility-profile, extreme-moves, data-coverage (build/show/trade-completeness/validate/status/clear), signal-coverage (validate/show), cache (rebuild-all/status) |
| `generator_cli.py` | Block & Generator-Profile Generation | generate-blocks, generate-profile, generate-all-profiles |
| `strategy_runner_cli.py` | Backtesting | run, run --generator-profile, validate |
| `docs_search_cli.py` | Search the whole documentation tree | search |
| `docs_build_cli.py` | Build the pages whose source is an article, look a term up, ask the linked websites ([Documentation Articles](documentation_articles_guide.md)) | build, find-term, check-external-links |

---

## Searching the documentation

A question about how something works usually has an answer somewhere under `docs/`, and the file
it sits in is the part nobody remembers. The terminal search ranks every passage of every document
in the tree and prints the best ones, each with the line to open:

```bash
python python/cli/docs_search_cli.py search pending order counters
```

```
🔍 Documentation — 2615 passages, best 8 for 'pending order counters'

   11.2  docs/glossary.md:313  § Glossary
         **pending-order counters** (`total_submitted`, … on the pending-orders report) — How a unit's …
   10.2  docs/architecture/architecture_execution_layer.md:178  § Pending Order Statistics
```

It uses the same ranking as the API's own search (`/api/v1/docs/search`), but over the whole tree:
the API searches only the documents it serves, because those are written for readers who cannot
open this repository. In VS Code the `📚 Docs: Search` entry, first in the list, asks for the term.

**Searching further collections.** `app_config.json::docs_search.extra_commands` lists commands the
search runs afterwards, each with the search term appended as its last argument — for material a
maintainer keeps outside the repository. Empty in a fresh clone; set it in your own
`user_configs/app_config.json`.

The search itself can be such a command. Given `--root`, it searches that one folder instead of the
documentation tree: one level deep, so a sub-folder can be a collection of its own, and with no extra
search after it. Its block is announced by the folder's name:

```json
"docs_search": {
  "extra_commands": [
    ["python", "python/cli/docs_search_cli.py", "search", "--root", "/path/to/my_notes"],
    ["python", "python/cli/docs_search_cli.py", "search", "--root", "/path/to/my_notes/archive"]
  ]
}
```

The repository names none of these folders; only your own configuration does.

**A folder kept current from elsewhere says how old it is.** Where such a folder is a snapshot that a
service refreshes, `docs_search.snapshot_stamps` names the JSON file inside it and the key that
records when it was fetched. Its block then carries the snapshot's age, and a snapshot older than a
day is flagged — a refresh that stopped shows where the copy is read, not only where somebody looks:

```json
"docs_search": {
  "snapshot_stamps": {"/path/to/my_snapshot": "meta.json::fetched_at"}
}
```

```
  1727 passages in my_snapshot, best 5   (snapshot 2h 51m old)
```

---


## Run configs — what a run was configured with

Every configuration that can start a run is registered under an id derived from its CONTENT, so
two runs naming the same id ran the same configuration and an edited file mints a new version
beside the old one. Nothing has to be registered by hand: listing or running a scenario set does
it, and an AutoTrader session registers its profile at boot.

```bash
python python/cli/run_config_cli.py list
python python/cli/run_config_cli.py history cautious_macd_sandbox.json
python python/cli/run_config_cli.py show d7d7799
```

`history` is the one worth knowing. It says not only THAT a config changed but what the change
touched, because every version carries three identities — the content id, `param_hash` (what the
algo decides) and `scope_hash` (which data runs):

```
  📜 configs/scenario_sets/cautious_macd_sandbox.json — 2 version(s)
    #  config_id      first seen         runs  what changed
    1  d7d779962397   2026-09-22 10:27      1  first registered
    2  7c60c44a56ef   2026-09-22 10:33      1  naming only — no decision, no scope
```

A version whose decisions and scope both held is a change of NAMING only: the bytes differ, what
the run would do does not. A file name several files have prints one table per file; the path in the
project asks for one of them.

## A) Data Pipeline - Import

Tick data is collected by the **TickCollector** (MQL5 Expert Advisor) and exported as JSON; signal
data arrives as JSONL from the signal producer. One import takes the import inbox, converts
them to Parquet and renders the bars for every configured timeframe.

> 📖 See `tick_collector_guide.md` for details on data collection.

### 📥 Import

| | |
|---|---|
| **VS Code** | `📥 Import` · `📥 Import (fetch packages)` · `📥 Import (Override)` · `📥 Package services` |
| **CLI** | `python python/cli/data_index_cli.py import [--override] [--only ticks\|signals] [--no-display] [--fetch]` · `python python/cli/data_index_cli.py package-sources [--check]` |
| **Purpose** | Import the import inbox — tick exports and signal files, loose or in zips — render bars, rebuild the discovery caches; with `--fetch`, first fetch the packages of every switched-on package service and acknowledge each one taken |

Each broker's timestamps are converted to UTC through its server clock rule in `market_config.json`
(see [Data Import Pipeline](data_pipeline/data_import_pipeline.md)); `--override` re-imports files that
already have a Parquet. Ticks come first, then the signals, then the discovery caches once.

**Flags:**
- `--override` — replace an existing Parquet instead of skipping the file
- `--only ticks` / `--only signals` — import only one kind; the other kind's files stay in the inbox
- `--no-display` — log line by line instead of showing the live screen
- `--fetch` — first fetch the packages of every switched-on package service — the data
  collector's tick packages, the RAG engine's signal packages — and acknowledge each one taken (see
  [Fetching from the package services](data_pipeline/data_import_pipeline.md#fetching-from-the-package-services));
  without it the import drains the inbox alone

`package-sources` lists every package service: what it delivers, whether it is switched on, its
endpoint and address, and which credential file answered — never a token. `--check` also reads
each switched-on service's list: the packages waiting for a receipt, those acknowledged, the last
one listed; it exits `1` when the list of a switched-on service could not be read, so a script can
rely on the exit code.

In a terminal the import shows one live screen with every step, machine memory as a bar and an
estimate from earlier imports; every line also goes to its own log file, which the summary names
at the end (`📝 Full log: logs/imports/import_<import_id>.log`). Exit code `0` = everything
imported, `1` = errors were counted, `130` = stopped. The screen, the log and the estimate are
described in [The import screen, its log and its estimate](data_pipeline/data_import_pipeline.md#the-import-screen-its-log-and-its-estimate).

Without the screen (`--no-display`, or output that is not a terminal) the import logs line by
line, each rendered symbol the moment it finishes:

```
📄 Processing: EURGBP_20251128_235635_ticks.json
   🕐 Server clock converted: -2 hours
      Server: 2025-12-01 00:00:00 → 2025-12-01 11:46:58
      UTC:    2025-11-30 22:00:00 → 2025-12-01 09:46:58
   ✅ Server clock America/New_York+7h → UTC offset -2h (broker_type=mt5)
   ✅ Sessions recalculated based on UTC time
✅ mt5/ticks/EURGBP/EURGBP_20251128_235635.parquet: 50,000 Ticks (UTC), Compression 20.0:1
...
Bar Pre-Rendering - Batch Mode (mt5)
[1/8] mt5/EURGBP:
  ├─ Loading tick data for mt5/EURGBP...
  ├─ Loaded 24,509,346 ticks
  ├─ M1: 388,082 bars rendered
  ...
  └─ ✅ mt5/EURGBP: 552,214 bars across 8 timeframes in 50.56s
...
✅ Rendered Bars: 4,417,712
```

---

## B) Data Overview

### 📊 Tick Data Report

| | |
|---|---|
| **VS Code** | `📊 Tick Data Report: mt5` / `📊 Tick Data Report: kraken_spot` |
| **CLI** | `python python/cli/data_index_cli.py tick-data-report [broker_type]` |
| **Purpose** | Complete report of all available symbols |

Shows for each symbol: time range, tick count, session distribution, spread statistics, market type.

Weekend accounting follows the market type from `market_config.json`: markets that close on
weekends report trading days and weekend counts, markets that trade around the clock do not.

Forex (MT5):

```
📊 mt5/EURUSD
   ├─ Time Range:    2025-09-17 17:58:35 to 2026-08-19 21:23:00
   ├─ Duration:      336 days (8067.4 hours)
   ├─ Trading Days:  240 (excluding 48 weekends)
   │  └─ Weekends:   48x complete (48 Sat, 48 Sun)
   ├─ Ticks:         27,119,848
   ├─ Files:         556
   ├─ Size:          569.2 MB
   ├─ Ø Spread:      13.4 Points (0.0120%)
   ├─ Frequency:     0.93 Ticks/Second
   │  └─ Sessions:   new_york: 5318570, sydney_tokyo: 8986214, transition: 169326, london: 12645738
   ├─ Market Type:   forex
   └─ Broker:        mt5
```

Crypto (Kraken Spot) — no weekend closure, and no spread line where the source carries no spread:

```
📊 kraken_spot/BTCUSD
   ├─ Time Range:    2026-01-24 14:19:46 to 2026-08-20 10:36:27
   ├─ Duration:      207 days (4988.3 hours)
   ├─ Trading Days:  207 (24/7 market, no weekend closure)
   ├─ Ticks:         11,581,323
   ├─ Files:         237
   ├─ Size:          327.3 MB
   ├─ Frequency:     0.64 Ticks/Second
   │  └─ Sessions:   24h: 11581323
   ├─ Market Type:   crypto
   └─ Broker:        kraken_spot
```

### 📚 Tick Index: Status

| | |
|---|---|
| **VS Code** | `📚 Tick Index: Status` |
| **CLI** | `python tick_index_cli.py status` |
| **Purpose** | Quick overview: number of symbols and files |

```
Index file:   data/processed/ticks_index.parquet
Last update:  2026-02-03 19:44:18
Broker Types: kraken_spot, mt5
Symbols:      16
Total files:  1462
```

### 📈 Bar Index: Status

| | |
|---|---|
| **VS Code** | `📈 Bar Index: Status` |
| **CLI** | `python bar_index_cli.py status` |
| **Purpose** | Overview of all timeframes per symbol |

```
USDJPY:
   Timeframes: D1, H1, H4, M1, M15, M30, M5
   Total bars: 203,864
   Source:     mt5 (collector v1.0.3 - 1.0.5)
      • D1: 108 bars [Ticks: 9,920,219, Ø 91,853/bar]
      • H1: 2,572 bars [Ticks: 9,920,219, Ø 3,857/bar]
      • M5: 30,853 bars [Ticks: 9,920,219, Ø 321/bar]
      ...
```

### 📈 Run Index: Status

| | |
|---|---|
| **VS Code** | `📈 Run Index: Status` |
| **CLI** | `python run_index_cli.py status` |
| **Purpose** | What the derived run index holds — the table `GET /api/v1/reports/runs` reads |

```
📇 Run Index — 6 run(s) · runs/runs_index.parquet

  20260830_173933_f54f1d3d  autotrader  14 artifact(s)  mock_session_test
  20260830_173819_81d96b02  simulation  18 artifact(s)  btcusd_mini_set__sweep_20260830_173753_c003
  20260830_173704_ce76e830  simulation  18 artifact(s)  multi_position_test
```

**`run_type` is the PIPELINE, never the nesting.** Two values only — `simulation` and `autotrader`.
A sweep combination is a `simulation` whose `parent_id` names its sweep; a session of a restarted
bot is an `autotrader` run whose `parent_id` names its deployment. A trading day of a session is
not a run: its day records lie inside the session's directory.

The artifact count is the length of the run's `artifacts` list — every report file it persisted,
by name. A run with none is not automatically incomplete: the header's `reporting` field says
whether it was commissioned to report at all. **The two pipelines produce different sets** (an
AutoTrader session has no `scenario_details` / `profiling` / `run_meta` / `aggregated_portfolio`), which
is why the index carries the list rather than a boolean — a consumer that only learned "yes, some"
would still be guessing which. A run with none exists as logs alone and is listed rather than
hidden.

### 📈 Run Index: Prune

| | |
|---|---|
| **VS Code** | `📈 Run Index: Prune (preview)` |
| **CLI** | `python run_index_cli.py prune [--orphans] [--keep-last N] [--older-than AGE] [--release-fixtures] [--keep RUN_ID] [--apply]` |
| **Purpose** | Remove what the run tree no longer needs — after showing exactly what that is |

**The preview is the default and it IS the product.** Without `--apply` nothing is touched. A run
directory is the only copy of its logs; the closest existing command, `discoveries coverage clear`,
deletes without ceremony because a cache is rebuildable — this is not that.

```
🧹 Prune Run Tree — PREVIEW (nothing deleted; add --apply)

  DELETE     87 · not runs (no header, not indexed)   0.3 MB
             runs/simulation/parity/20260830_175903_00557431
             … 82 more
  DELETE     49 · older than the 2 newest of their family   18.0 MB
  DELETE     12 · sweep directories left without a single combination   17.8 MB
  KEEP       35 · reporting=expected, no artifacts — crashed or still running
  KEEP        2 · hold field_study.jsonl (evidence behind a release gate)
  KEEP        2 · current catalog fixtures — what a consumer pins now
  KEEP       32 · complete
  SKIP       17 · sweep directories — not runs, deliberately header-less

  The run-results ledger KEEPS its rows: 430 fragment(s) remain, including those of the runs above.
```

**What it will never delete, whatever flags are given:**

- a run with `reporting=expected` and **no artifacts** — it crashed before reporting or is still
  going. A crashed run is the only record of that failure and the most valuable directory there is
- a run holding `field_study.jsonl` — the raw evidence behind a real-money release certificate
- a run whose own header says `run_purpose: certificate` — asked of the header on disk, never of
  the index, whose purpose of an older run is derived from today's configuration

- a directory holding a run header that the index does not list — a run, not an orphan; a lost
  index row is repaired by a rebuild, never by deleting the run
- a run whose header exists and cannot be read — no guard can clear it

**What it keeps, and what it keeps until told otherwise:** every run of an entry's CURRENT fixture
catalog production is kept, whatever the selectors and flags say — it is what a consumer pins now,
and to drop one, produce the entry again ([Fixture Catalog](architecture/fixture_catalog.md)). An
entry the catalog no longer declares has no current production, so its runs count as superseded. A
SUPERSEDED production that passed its check is kept too, because a consumer may still pin it until
they have moved to the new ids; only `--release-fixtures` removes it, given once
the consumer has re-pinned. A production that failed its check protects nothing.

**The selectors** (`--keep-last`, `--older-than` and `--orphans` are opt-in; the last one is
always on):

| Flag | Removes |
|---|---|
| `--keep-last N` | per scenario set / AutoTrader profile, all but the N newest complete runs. **A sweep is the unit, not the combination** — the N newest sweeps survive WHOLE, the rest go WHOLE, because a half-pruned sweep leaves a `ranked.csv` ranking runs that no longer exist |
| `--older-than AGE` | runs that started longer ago than `AGE`, written as whole days or hours (`30d`, `12h`). The age comes from the run header's own start time, never from the run id |
| `--orphans` | directories that are not runs: no header, not in the index, and no run anywhere below them — a set's directory holding a stray file beside its runs is never one. Never sweep directories (correctly header-less) and never a run's own `io/`, `scenario_logs/`, … |
| `--release-fixtures` | the runs of the fixture catalog's superseded productions, and only those — given alone, it leaves every other run of their families in place; a current production is never released |
| `--keep RUN_ID` | nothing — it keeps the named run whatever the selectors say, for a run a consumer still reads outside the catalog; repeat it for several |
| *(always on)* | `reporting=none` with no artifacts — commissioned to produce nothing, and it did not |

**`--keep-last` and `--older-than` compose as KEEP rules, not as delete rules.** "Keep the
newest five" and "keep the last month" are different questions — a bot running once a day
answers them very differently from one running forty backtests an hour — so a run goes only
when EVERY selector given releases it. Measured on a real tree:

```
prune --keep-last 2                    DELETE 15
prune --older-than 1h                  DELETE 27
prune --keep-last 2 --older-than 1h    DELETE 15    ← the intersection, never the union
```

The other reading would throw away a run that is among the newest two of its set merely for
being old, which is the opposite of what asking for both means.

`--apply` deletes, then **rebuilds the index**: it is derived, so it follows the tree rather than
being edited alongside it. One unremovable directory is reported and does not abort the rest.

**No config default, deliberately.** This command is the trigger, and it stays that way: a
retention rule that fires by itself is a deletion nobody asked for. An AutoTrader session's rotated
logs are the one exception and for a stated reason — they belong to a session that is still
running, where nobody is present to trigger anything (see below).

### 📈 Run Index: Rebuild

| | |
|---|---|
| **VS Code** | `🔄 Rebuild index: runs` |
| **CLI** | `python run_index_cli.py rebuild` |
| **Purpose** | Rebuild the index from the per-run `header.json` files |

The index is DERIVED, and this command is what makes that true rather than merely stated: it may
be deleted or go stale without anything being lost. The headers are the source; the index is the
read path. Rebuild after moving the run tree, after restoring runs from a backup, or whenever the
index and the tree disagree.

```
🔄 Rebuilding Run Index
✅ 162 run(s) indexed → runs/runs_index.parquet
```

A run with no header is skipped — it cannot be identified, which is the condition the header
exists to end. A duplicate id is reported rather than resolved: a minted id cannot collide, so a
duplicate means two directories carry the same header — a copy, or a hand-edited one.

### 📚 File Coverage: SYMBOL

| | |
|---|---|
| **VS Code** | `📚 File Coverage: mt5/EURUSD` |
| **CLI** | `python tick_index_cli.py file-coverage mt5 EURUSD` |
| **Purpose** | File list for a symbol |

```
📊 File Coverage: mt5/EURUSD
Files:       113
Ticks:       5,268,906
Size:        100.6 MB
Start:       2025-09-17T17:58:35
End:         2026-01-02T20:56:56

Files:
   • EURUSD_20250917_205834.parquet
   • EURUSD_20250918_092100.parquet
   ...
```

---

## C) Data Quality

### 📊 Data Coverage: Validate All

| | |
|---|---|
| **VS Code** | `🔍 Disc - Data Coverage: Validate All` |
| **CLI** | `python discoveries_cli.py data-coverage validate` |
| **Purpose** | Quick gap check across all symbols |

```
🔍 Validating All Symbols

📂 kraken_spot:
  ✅ ADAUSD: No issues
  ⚠️  BTCUSD: 0 moderate, 1 large gaps
  ✅ DASHUSD: No issues

📂 mt5:
  ⚠️  AUDUSD: 1 moderate, 2 large gaps
  ⚠️  EURUSD: 1 moderate, 2 large gaps
...
Use 'show BROKER_TYPE SYMBOL' for detailed gap analysis
```

### 📊 Data Coverage: Show Gap Report

| | |
|---|---|
| **VS Code** | `🔍 Disc - Data Coverage: mt5/EURUSD` |
| **CLI** | `python discoveries_cli.py data-coverage show mt5 EURUSD` |
| **Purpose** | Detailed gap analysis for a symbol |

Classifies gaps automatically:
- ✅ **Weekend** - Expected market closure (Friday 17:00 → Sunday 17:00 New York: 21:00 UTC in summer, 22:00 in winter)
- ✅ **Holiday** - Holidays (Christmas, New Year)
- ⚠️ **Short** - Small gaps < 30min
- ⚠️ **Moderate** - 30min to 4h
- 🔴 **Large** - > 4h

Each gap is read by whose data it lies in — the origin class of the tick files around it. In a
venue's published history (`external`) nobody traded there and there is nothing to re-collect; in
our own collection the line says whether the collector was running. The newest ten of each category
are listed, the rest are counted by year and origin, and the recommendations are for our own
collection only. Details: [discovery_system.md](discovery_system.md), *Data Coverage Details*.

```
📊 DATA COVERAGE REPORT: mt5/GBPUSD
Market Type:  forex
Time Range:   2025-09-17 17:58:00 UTC
           → 2026-10-09 20:56:00 UTC

GAP ANALYSIS:
✅ Weekend:      54 gaps (expected)
✅ Holiday:      2 gaps (expected)
⚠️  Short:        340 gaps (< 30 min)
⚠️  Moderate:     1 gaps (30min - 4h)
🔴 Large:        4 gaps (> 4h)

GAPS — the most recent of each category, newest first:
🔴 LARGE — all 4
   2026-09-18 20:56 → 09-21 08:39   59h 43m (59.72h · 2.5d)   between two files, collection resumed 59h 42m later · lost 2 trading days   [production]
   2026-07-29 15:34 → 20:42         5h 8m (5.13h)             inside GBPUSD_20260729_161731.parquet, the collector was running   [production]
   …
ℹ️  SHORT — the last 10 of 340
   2026-10-08 20:57 → 21:00         3m (0.05h)                inside GBPUSD_20261008_174312.parquet, the collector was running   [production]
   …

BY YEAR AND ORIGIN (short · moderate · large, and the hours without data):
   year  origin            short  moderate   large       hours
   2025  production          153         1       2        62.8
   2026  production          187         0       2        75.1

💡 RECOMMENDATIONS (our own collection):
   • Short gaps in our collection - likely MT5 restarts or connection blips (usually harmless)
   • 🔴 Large gaps in our collection - consider re-collecting data for these periods
   …
```

### 📊 Data Coverage: Trade Completeness

| | |
|---|---|
| **VS Code** | `🔍 Disc - Data Coverage: Trade Completeness` |
| **CLI** | `python discoveries_cli.py data-coverage trade-completeness kraken_spot ETHUSD --start 2026-11-16T00:00:00+00:00 --end 2026-11-16T06:00:00+00:00` |
| **Purpose** | Our trades against the venue's own trade list over a window |

The gap report and its missing-trades section count what our files lack by the venue's trade ids,
which is an upper bound: a venue may allocate ids that never become public trades. This reads the
venue's public trade list over the window — no account, about one page of a thousand trades a
second — and compares it with our files trade by trade. A list it could not read is reported as not
read, never as a window without trades. It changes nothing in the archive; filling what it finds is
the tick backfiller's.

```
🔎 TRADE COMPLETENESS: kraken_spot/ETHUSD
Window:        2026-11-16 00:00:00 → 2026-11-16 06:00:00 UTC
Our trades:    8,886
Venue trades:  8,889
Missing:       3 (0.034 %) in 1 run(s)
   2026-11-16 03:47:22 UTC        3 trade(s) over 0 s
```

### 📊 Data Coverage: Build Cache

| | |
|---|---|
| **VS Code** | `🔍 Disc - Cache: Rebuild All` |
| **CLI** | `python discoveries_cli.py data-coverage build` |
| **Purpose** | Pre-compute gap reports for all symbols |

```
🔧 Building Data Coverage Report Cache
Force Rebuild: DISABLED (skip valid caches)

✅ Data coverage cache built: 16 generated, 0 skipped, 0 failed (16 total) in 8.23s
```

### 📊 Data Coverage: Status

| | |
|---|---|
| **VS Code** | `🔍 Disc - Data Coverage: Status` |
| **CLI** | `python discoveries_cli.py data-coverage status` |
| **Purpose** | Show cache status |

```
📦 Data Coverage Report Cache Status
Cache Dir:     data/processed/discovery_caches/data_coverage_cache
Cache Files:   16
Cache Size:    0.02 MB
------------------------------------------------------------
Total Symbols: 16
  ✅ Cached:   16
  ⚠️  Stale:    0
  ❌ Missing:  0
```

---

## D) Volatility Profiling & Discoveries

> 📖 See [Discovery System](discovery_system.md) for architecture, cache system and details.

### 📊 VOLATILITY PROFILE

| | |
|---|---|
| **VS Code** | `🔍 Disc - Volatility Profile: mt5/USDJPY` |
| **CLI** | `python discoveries_cli.py volatility-profile mt5 USDJPY` |
| **Purpose** | ATR volatility, session activity, cross-instrument ranking |

Results are cached and only recalculated when source data changes.

**Parameters:**
- `--force` — Ignore cache and rebuild profile
- `--timeframe` — Timeframe override (default: M5, non-M5 bypasses cache)

Builds volatility profile for strategic scenario planning:

```
📊 VOLATILITY PROFILE: GBPUSD
Data Range:     2025-09-17 → 2026-01-02 (107 days)
Timeframe:      M5

📈 VOLATILITY DISTRIBUTION (ATR-based)
   Very Low       (<0.50):   186 periods  10.6%  →  7d 18h
   Low        (0.50-0.80):   537 periods  30.6%  → 22d  9h
   Medium     (0.80-1.20):   511 periods  29.1%  → 21d  7h
   High       (1.20-1.80):   425 periods  24.2%  → 17d 17h
   Very High      (>1.80):    97 periods   5.5%  →  4d  1h

📊 SESSION ACTIVITY
   London (584 periods, 24d 8h):
      Avg density:    6,578 ticks/hour
      Regimes:        VL: 0% | L: 1% | M: 34% | H: 52% | VH: 12%

   New York (364 periods, 15d 4h):
      Avg density:    4,340 ticks/hour
      Regimes:        VL: 6% | L: 35% | M: 40% | H: 16% | VH: 3%
```

**Cross-Instrument Ranking** - Compares all symbols:

```
📊 CROSS-INSTRUMENT RANKING

📈 Volatility Ranking (ATR-based):
   1. NZDUSD   100.0%  ██████████ ← Highest
   2. AUDUSD    91.7%  █████████░
   3. USDJPY    76.5%  ████████░░
   ...

💧 Liquidity Ranking (Ticks/Hour):
   1. USDJPY     5,649  ██████████ ← Highest
   2. GBPUSD     4,827  ████████░░
   ...

⚡ Combined Score (Volatility × Liquidity):
   1. USDJPY     76.5   ██████████ ← Highest
   2. GBPUSD     42.7   ██████░░░░
```

### 🔍 EXTREME MOVES

| | |
|---|---|
| **VS Code** | `🔍 Disc - Extreme Moves: mt5/USDJPY` |
| **CLI** | `python discoveries_cli.py extreme-moves mt5 USDJPY` |
| **Purpose** | Find extreme directional price movements (LONG/SHORT) |

Scans bar data with ATR-based normalization over configurable window sizes. Results are cached and only recalculated when source data changes.

```
==================================================================================================================================
EXTREME MOVE DISCOVERY: USDJPY
==================================================================================================================================
Broker:         mt5
Timeframe:      M5
Bars Scanned:   38,989
Avg ATR:        0.038
Pip Size:       0.01

------------------------------------------------------------------------------------------------------------------------------------------------------
LONG Extreme Moves (top 10)
------------------------------------------------------------------------------------------------------------------------------------------------------
  #  ATR Mult      Pips   Adverse       Entry     Extreme    Adverse@        Exit    W-ATR    Bars     Ticks                 Start                   End
  1    117.04     580.7       0.0     147.471     153.277     147.471     151.231    0.050    2000    680633      2025-10-05 02:35      2025-10-12 01:10
  2     83.22     303.1       2.3     154.865     157.896     154.842     156.846    0.036    2000    599766      2025-11-17 12:15      2025-11-24 10:50
  ...
```

**Columns:**
- `ATR Mult` — Movement as a multiple of the average ATR within the window
- `Pips` — Directional movement Entry → Extreme in pips
- `Adverse` — Maximum drawback against the movement direction (in pips)
- `Entry/Extreme/Adverse@/Exit` — Price levels (entry, extreme point, worst drawback, exit)
- `W-ATR` — Average ATR over the window (raw price units)
- `Bars` — Window width in bars
- `Ticks` — Number of ticks in the time window

**Parameters:**
- `--top` — Number of top results per direction in the display (default: 10, all are cached)
- `--force` — Ignore cache and re-scan
- `--timeframe` — Timeframe override (default: M5)

### 🔍 SPREAD ESTIMATE

| | |
|---|---|
| **VS Code** | `🔍 Disc - Spread Estimate: kraken_spot/ETHUSD` · `🔍 Disc - Spread Estimate: Build Cache (all symbols)` |
| **CLI** | `python spread_estimate_cli.py show kraken_spot ETHUSD` · `python spread_estimate_cli.py build` |
| **Purpose** | How wide the spread was in years whose ticks recorded no quote |

A tick without a quote carries bid = ask = the traded price, so a backtest over it crosses no
spread. The spread can still be estimated from the trades: Kraken records the aggressor of every
trade, and a buy and a sell close together in time straddle the spread. The command reads the
symbol's tick files one at a time and prints, per year, origin class and quote regime, the
estimate from consecutive opposite-side trades within one second — a burst of fills of one order
counted once — beside Roll's textbook estimator. Where a file did record a quote, the quoted and
the effective spread stand beside the estimate, which is how it is checked.

```
   year  origin      quote           pairs  median    mean     p90    roll  quoted  effective
   2018  external    no_quote      192,838    4.58    8.81   24.65    3.57       —          —
   2024  external    no_quote      182,140    0.04    1.60    5.69    1.83       —          —
   2026  production  quoted        101,118    0.08    0.52    1.60    0.64    0.35       0.75
```

All figures are in basis points of the price. `mean` is capped at the 99th percentile: it is the
expected cost, half of it per fill. The median is shown but is no cost measure — where more than
half the pairs print at one price, it reads zero. Measured 2026-10-15 over all ETHUSD files, in
18 s: on the files with a quote the estimate's mean (0.52) lies between the quoted (0.35) and the
effective spread (0.75).

**Parameters:**
- `--year` — print that year's days instead of the yearly table

**`build` — the cache a backtest reads.** `python spread_estimate_cli.py build` measures the day
estimates of every symbol with a file without a quote and caches them in
`discovery_caches/spread_estimate_cache/`; `build kraken_spot ETHUSD` does one symbol. A valid
cache is skipped — it stays valid until a new file without a quote arrives or the estimator
changes — and `--force` measures again anyway. The import's cache rebuild and
`discoveries_cli.py cache rebuild-all` build it too. Measured 2026-10-16: ETHUSD 21 s, every
Kraken symbol about two minutes, a valid cache read in under a second.

```
📏 kraken_spot/ETHUSD: 3,869 day(s) cached, 2015-08-11 → 2026-09-18
```

---

## E) Scenario Generation

### 📊 Generator - Blocks

| | |
|---|---|
| **VS Code** | `⚡ Generator - 40 Blocks mt5/USDJPY` |
| **CLI** | `python generator_cli.py generate-blocks mt5 USDJPY --block-size 12 --count 40` |
| **Purpose** | Chronological time blocks for systematic testing |

Generates consecutive time windows with configurable length. Automatically detects gaps, splits regions, and warns about data-start and post-gap blocks.

```
Coverage: 1752.7h usable, 818.3h gaps filtered (20 gaps: 15 weekend, 2 holiday, 1 moderate, 2 large)

⚠️ Block #07: Short block 5.0h < 12h target
   Time: 2025-09-26 16:00 → 2025-09-26 21:00 UTC (Fri)
   Reason: End of continuous data region - Weekend gap follows (48.0h) 🟢

============================================================
  Generation Summary
============================================================
  Symbol:      USDJPY
  Broker:      mt5
  Block size:  12h
  Regions:     4 (3 interrupting gaps)
  Blocks:      40

  Warnings (2):
   ⚠️ Block #01 starts at data begin (2025-09-18 00:00 UTC)
   ⚠️ Block #12 follows a LARGE gap (18.3h)

  Errors:      (none)
============================================================
```

**Parameters:**
- `--block-size` — Target block size in hours (default: 6)
- `--count` — Max number of blocks (None=all)
- `--start` / `--end` — Date filters (ISO format)
- `--max-ticks` — Max ticks per scenario

### 📊 Generator - Profile (ATR-Minima)

| | |
|---|---|
| **VS Code** | `⚡ Generate Profile: mt5/EURUSD (volatility_split)` |
| **CLI** | `python generator_cli.py generate-profile mt5 EURUSD --start 2025-09-01T00:00:00 --end 2025-10-01T00:00:00 --mode volatility_split` |
| **Purpose** | Pre-computed, immutable generator profile with volatility-based splitting |

Generates a generator profile (JSON) with blocks split at ATR minima — the quietest volatility periods. Produces metadata per block (regime, ATR, session, split reason) for correctness analysis.

**Parameters:**
- `--start` / `--end` — Time range (ISO format, required)
- `--mode` — `volatility_split` (default) or `continuous`
- `--output` — Custom output filename

**Profile Run (single file):**
```bash
python python/cli/strategy_runner_cli.py run my_set.json \
  --generator-profile configs/generator_profiles/volatility_split/mt5_EURUSD_profile_vol_20260322_1219.json
```

**Multi-Profile Run (multiple files or directory):**
```bash
# Pass multiple profile files
python python/cli/strategy_runner_cli.py run my_set.json \
  --generator-profile profiles/mt5_EURUSD_profile_vol.json profiles/mt5_GBPUSD_profile_vol.json

# Pass a directory — all *.json files inside are auto-discovered
python python/cli/strategy_runner_cli.py run my_set.json \
  --generator-profile configs/generator_profiles/volatility_split
```

Multiple generator profiles are merged into a single batch with globally unique scenario indices. Scenario
names follow the pattern `{SYMBOL}_{mode}_{block_index:02d}` (e.g. `BTCUSD_vol_00`,
`EURUSD_cont_03`). The batch summary header shows profile count and symbol count for profile runs.

Profile blocks replace the scenario set's `scenarios[]` array. Global config (strategy, execution) is still loaded from the scenario set.

**Profile config resolution:** The profile generator uses market-specific defaults from
`market_config.json` (`generator_profile_defaults` per market type), falling back to
`generator_config.json`. This means Forex and Crypto automatically get different block size limits
and ATR thresholds.

### 📊 Generator - All Profiles (Batch)

| | |
|---|---|
| **VS Code** | `⚡ Generate All Profiles (volatility_split)` |
| **CLI** | `python generator_cli.py generate-all-profiles --mt5-start ... --mt5-end ... --kraken-spot-start ... --kraken-spot-end ... --mode volatility_split` |
| **Purpose** | Generate profiles for all symbols across all configured brokers in one pass |

Iterates over all broker types and all symbols from the bar index. Start/end times are specified per broker type (different data collection periods).

**Parameters:**
- `--mt5-start` / `--mt5-end` — Time range for mt5 symbols (required)
- `--kraken-spot-start` / `--kraken-spot-end` — Time range for kraken_spot symbols (required)
- `--mode` — `volatility_split` (default) or `continuous`

Each symbol gets its market-specific profile config (e.g., Forex: `max_block_hours=24`, Crypto: `max_block_hours=72`).

### Output: Scenario Set JSON

The generator produces a JSON configuration:

```json
{
  "version": "1.0",
  "scenario_set_name": "USDJPY_blocks_20260109_0742",
  "global": {
    "strategy_config": {
      "decision_logic_type": "CORE/aggressive_trend",
      "worker_instances": {
        "rsi_fast": "CORE/rsi",
        "bollinger_main": "CORE/bollinger"
      }
    },
    "trade_simulator_config": {
      "balances": { "EUR": 10000 }
    }
  },
  "scenarios": [
    {
      "scenario_name": "USDJPY_blocks_01",
      "symbol": "USDJPY",
      "start_date": "2025-09-18T16:00:00+00:00",
      "end_date": "2025-09-19T04:00:00+00:00",
      "enabled": true
    }
  ]
}
```

---

## F) Backtesting

### 🔬 Run Scenario

| | |
|---|---|
| **VS Code** | `🔬 Run eurusd_3_windows_reference` |
| **CLI** | `python strategy_runner_cli.py run eurusd_3_windows_reference.json` |
| **Purpose** | Backtesting run with a scenario set configuration |

Executes all scenarios in parallel and shows live progress:

```
🔬 Strategy Runner
Scenario Set: eurusd_3_windows_reference.json

╭─────────────────────── 🔬 Strategy Execution Progress ───────────────────────╮
│ ⚡ System Resources │ CPU: 0.0% │ RAM: 2.7/30.3 GB │ Completed: 3/3          │
│                                                                              │
│  ✅  GBPUSD_window_01  ████████████████████  $99,788.20 (-$211.80)           │
│                        100.0%                Trades: 66 (2W / 64L)           │
│  ✅  GBPUSD_window_02  ████████████████████  $99,876.60 (-$123.40)           │
│                        100.0%                Trades: 39 (1W / 38L)           │
│  ✅  GBPUSD_window_03  ████████████████████  $99,851.79 (-$148.21)           │
│                        100.0%                Trades: 52 (1W / 51L)           │
╰──────────────────────────────────────────────────────────────────────────────╯
```

**Results:**

```
🎉 EXECUTION RESULTS
✅ Success: True  |  📊 Scenarios: 3  |  ⏱️  Time: 37.96s

📊 AGGREGATED PORTFOLIO (ALL SCENARIOS)
   Total Trades: 157 (L/S: 82/75) |  Win/Loss: 4W/153L  |  Win Rate: 2.5%
   Total P&L: -$483.41  |  Profit Factor: 0.01
   Max Drawdown: -$216.50 (0.2%)

⚡ PERFORMANCE
   Tick Run Time:      30.5 seconds
   Ticks/Second:       8,856 (processing rate)
   Speedup:            2,360x (20 hours → 30 seconds)
```

**Exit codes** (#372) — the run outcome reaches the process, so wrappers and CI can read it:

| Code | Meaning |
|---|---|
| `0` | every scenario completed |
| `1` | the process did not complete — startup abort or an uncaught exception |
| `2` | the batch ran, but scenarios failed |
| `3` | the batch ran, no scenario crashed, but errors were logged |

### 📙 List Scenarios — the config directory

| | |
|---|---|
| **VS Code** | `📙 List Scenarios` |
| **CLI** | `python python/cli/config_directory_cli.py list [--kind scenario_set\|autotrader_profile] [--refresh]` · `… show <file>` |
| **Purpose** | Every configuration that can start a run — scenario sets AND AutoTrader profiles — with what each declares and how often it ran (#554) |

The same model `GET /api/v1/directory` serves. It reads each file's raw JSON and never runs the
loader, so it is fast (a lean CLI: no batch pipeline imported) and a file being edited shows as
`unreadable` with its reason instead of disappearing. A file that can be read but holds something no
run accepts, such as a misspelt key, stands under *REFUSED AT THE START* with the reason; what only
loading finds is `validate`'s ([What a file shows before a
run](config_cascade_guide.md#-what-a-file-shows-before-a-run)). A stress variant is listed with its
base's scenarios. The list names each file by its path in the project. `show <file>` adds the scenarios and the runs started from the file; like `layers` and
`validate` it takes that name, or the file name where only one file has it
([Naming a configuration](user_configs_override_system.md#naming-a-configuration)).

### 📙 Show Configuration Layers — every value and the layer that set it

| | |
|---|---|
| **VS Code** | `📙 Show Configuration Layers` (prompts for the file) |
| **CLI** | `python python/cli/config_directory_cli.py layers <file> [--scenario <name>]` |
| **Purpose** | Every value of a scenario set or an AutoTrader profile, with the layer that set it and what it overrides or repeats — without a run (#674) |

The values are the ones a run of the file would record, by the paths of its rendered document: a
model's or a parameter's default reads `code default — set in no file`, and a value one file sets over
another says what it overrides or that it repeats it. A scenario set shows its own values, then what
every scenario shares, then what each scenario holds on its own; `--scenario` keeps one scenario. It
loads the file through the real loader and writes nothing a run writes, a stress variant's base
included. What a run logs at its start is the short form:
[What a Run Shows at Its Start](config_cascade_guide.md#-what-a-run-shows-at-its-start).

### 📙 Validate Scenario Sets

| | |
|---|---|
| **VS Code** | `📙 Validate Scenario Sets` |
| **CLI** | `python python/cli/strategy_runner_cli.py validate [file ...]` |
| **Purpose** | Run the REAL loader — cascade, structural guard, Pydantic — over every scenario set the directory lists, and name each refusal |

It is its own command, not part of the listing, because the loader creates directories and
logs. It finds what the listing cannot, such as a missing field or a value of the wrong type, and writes
no record. Parameter names are not checked here: that happens at the start of a batch.

### 🔀 Divergence Report — a live deployment against backtests of its windows

| | |
|---|---|
| **VS Code** | `🔀 Divergence Report: compare (prompt)` |
| **CLI** | `python python/cli/divergence_report_cli.py compare --deployment <id> --decision-timeframe D1` |
| **Purpose** | Hold a live deployment against backtests of exactly its windows, built from what its sessions recorded, and judge the divergence by the rules fixed before the run (#512) |

Step by step, from copying the live system's records to reading the verdict:
[Comparing a Live Bot With Its Backtest](user_guides/divergence_report_guide.md).

The live side is read from the deployment's records — this machine's stores, or `--records` a copy of
the bot host's data home. Each segment's window is backtested from the session's own warmup and
frozen broker configuration; the gate refuses a backtest that does not run the session's code; the
gaps, the measures and the venue's own record follow; the verdict ends each measure passed, failed
or not checked. Where live orders filled, a second backtest at their measured latency shows measure
2b beside the verdict, never in it. The report is printed and kept under
`runs/divergence/<report_id>/`.

| Option | Meaning |
|---|---|
| `--until <boundary>` | The trading-day boundary the comparison ends at; the last sealed one when omitted. The archive must reach past it — otherwise the segment waits for the import |
| `--records <dir>` | A copy of the bot host's data home to read the sessions from |
| `--reading rehearsal` | Read as the rehearsal: no floor of compared days, measure 2 described |
| `--declared-stop <instant>,<changed\|unchanged>[,<note>]` | A stop the operator declares; repeatable |
| `--ledger-credentials <name>` | The key that may read the venue's ledger, as configured (`venues/kraken_ledger_credentials.json`) |

Exit codes: `0` every segment compared and passed · `2` a segment not compared (the archive, the
backtest or the gate refused) · `3` a compared segment failed or was not checked.

**`aa` — the instrument checked first.** The verdict's backtests run on the current tree, not on the
release the sessions ran. `aa` proves the two compute the same: it backtests each window twice with
the same inputs — once from a checkout of the sessions' release, once from this tree with its state
frames on — and compares the order events and the trades value by value. Both read only what both
releases understand: the sessions' strategy and account, the archive's warmup, the broker file.

```
python python/cli/divergence_report_cli.py aa --deployment <id> \
    --release-tree <checkout of the sessions' release> --window 2026-08-15,2026-11-06
```

| Option | Meaning |
|---|---|
| `--release-tree <dir>` | A checkout of the commit the sessions ran, e.g. `git worktree add --detach <dir> v1.5.0` |
| `--window <start>,<end>` | A window to backtest; repeatable. Without one, the deployment's own windows — choose one where the strategy trades, or there is nothing to compare |
| `--until <boundary>` | Where the deployment's own windows end |
| `--records <dir>` | A copy of the bot host's data home to read the sessions from |

Both backtests run as processes of their own trees against one data home, so `FINIEX_DATA_HOME`
must name one, and it must hold no `python/` directory: on the release's import path, code there
would mix into the release's own. A window is IDENTICAL only where the release's run reports the
sessions' commit, this tree's run a commit with no uncommitted changes, both the same broker
document, and no bar file was rendered between the two runs; otherwise it is not checked, with why.
Kept beside the comparisons as `aa_report.json` and `aa_report.txt`.

Exit codes: `0` every window identical · `2` refused, or a window not checked · `3` a window differs.

### 🔀 Behaviour Comparison — one fixed backtest on two code stands

| | |
|---|---|
| **VS Code** | `🔀 Behaviour Comparison: compare (prompt)` |
| **CLI** | `python python/cli/behaviour_comparison_cli.py compare --scenario-set <path> --old-framework <rev> --new-framework <rev>` |
| **Purpose** | Run the same scenario set on the code that runs now and on the code to be deployed, each from a throwaway tree and a scratch data home, prove that both ran on their own code, and say what their records agree and disagree on (#641) |

| | |
|---|---|
| **VS Code** | `🔀 Behaviour Comparison: check (prompt)` |
| **CLI** | `python python/cli/behaviour_comparison_cli.py check --profile <path> --old-framework <rev> --new-framework <rev>` |
| **Purpose** | Before a deploy: whether these two code stands were compared for this bot, and with which result. Runs nothing; a deploy nobody compared reads `NOT CHECKED` |

What it does and what it does not do yet:
[Comparing Two Code Stands Before a Deploy](user_guides/behaviour_comparison_guide.md).

| Option | Meaning |
|---|---|
| `--scenario-set <path>` | `compare`: the scenario set both stands run, as a file path |
| `--profile <path>` | `compare`, in place of a scenario set: the deployment's profile — runs the set its `deployment.tested_by` names and keeps a checkpoint. `check`: the deployment asked about |
| `--old-framework <rev>` · `--new-framework <rev>` | The framework revisions: a branch, a tag or an abbreviation |
| `--framework-repo <dir>` | The framework repository; this tree's when omitted |
| `--strategy-repo <dir>` | The strategy repository, below the data home; with it, `--old-strategy` and `--new-strategy` |

A change to the framework's documents and tests only, or to comments in either repository, ends the
comparison before it builds anything; every other change of a strategy repository runs, because its
layout is its author's. The two runs' records are then held against each other value by value, and
the result names each kind of record `IDENTICAL`, `DIFFERENT`, `UNSTABLE`, `RESHAPED` or `UNSEEN`.
Nothing of the data home it runs on is written but the checkpoint of a deployment; each stand's folder
is removed when the comparison ends.

Exit codes: `0` nothing executable changed, or the result is `IDENTICAL` or `RESHAPED` · `3` the
result is `DIFFERENT` or `UNSTABLE` · `2` refused, a stand could not be built, ran no backtest or loaded
other code, the data moved while the stands ran, its checkpoint could not be written, or a deploy
reads `NOT CHECKED` · `1` an error · `130` interrupted.

---

## G) Technical Tools (Advanced)

### 🛠️ Inspect Ticks & Bars

| | |
|---|---|
| **VS Code** | `🛠️ Inspect Ticks&Bars: mt5` / `🛠️ Inspect Ticks&Bars: kraken_spot` |
| **CLI** | `python data_index_cli.py inspect mt5 EURUSD M30` |
| **Purpose** | Display Parquet schema, metadata and sample data |

Useful for understanding the raw data structure:

```
📁 File Information:
   File:       EURUSD_20250917_205834.parquet
   Ticks:      50,000

📋 Parquet Metadata:
   broker          = Vantage International Group Limited
   data_collector  = mt5
   market_type     = forex_cfd

🔧 Schema:
   timestamp       : timestamp[ns]
   bid             : float
   ask             : float
   spread_points   : int32
   session         : string

📊 Sample Data (first 10 rows):
            timestamp       bid      ask  spread_points   session
0 2025-09-17 17:58:35   1.18508  1.18522            14  new_york
1 2025-09-17 17:58:37   1.18509  1.18522            12  new_york
```

### 📈 Store: Catalog

| | |
|---|---|
| **VS Code** | `📈 Store: Catalog` |
| **CLI** | `python python/cli/store_cli.py catalog [--sizes]` · `… rebuild <store> [--accept-loss]` · `… rebuild --all` |
| **Purpose** | Every data store: its kind, root, index state, entry count, what it is for and where it is explained |

Below the table it lists the indexes that need a rebuild, then two advisories when they apply — a
release gate whose newest certificate has expired, and a broker fee structure frozen more than
ninety days ago:

```
  ⏰ Release certificate expired
      benchmark            the newest certificate (1.4.0) was valid until 2026-12-14

  ⏰ Fee structure frozen long ago
      kraken_spot          frozen 2026-09-08, 266 days ago — past the 90-day window. Re-freeze it from a live-adapter session's divergence warning, or confirm it still holds
```

A fee rate is a declared assumption. A live-adapter session compares it with the venue on every start; a
reader who runs only backtests would never see that warning, which is why the catalog asks.

`rebuild --all` rebuilds every index a rebuild restores fully and names the one it leaves out:
`run_configs`, whose index alone knows which file each configuration version came from, when it
was first seen and how often it ran. Rebuilding it empties every history, so it runs only alone and
only with `--accept-loss`.

### 📈 Store: Entry Members

| | |
|---|---|
| **VS Code** | `📈 Store: Entry Members (runs)` |
| **CLI** | `python python/cli/store_cli.py entry-members <store> [--markdown]` |
| **Purpose** | Every file one entry of a store may hold — for a run or a sweep: its shape, which pipeline writes it and when, and which run index column lists it |

`--markdown` prints the table the [Store Entry Members](architecture/store_entry_members.md)
document carries; a test holds the two together. A store whose entry is a single file says so.

### 📈 Store: Run Footprint

| | |
|---|---|
| **VS Code** | `📈 Store: Run Footprint` (asks for the run id) |
| **CLI** | `python python/cli/store_cli.py run-footprint <run_id>` |
| **Purpose** | One run's directory against its declaration and the footprint it closed with: closed or not, and every file present, skipped, failed, lost or late |

It exits 1 when something needs a look — a lost, failed or late file, a file nobody declared, or a
run that never closed — so a script can ask it. A run still going reads as running and exits 0.
Runs from before footprints existed have none and read as not closed. What each state means:
[Store Entry Members](architecture/store_entry_members.md), *The footprint a run closes with*.

### Index Rebuild (Maintenance)

| | |
|---|---|
| **VS Code** | `🔄 Rebuild index: ticks (own manager, #583)` / `🔄 Rebuild index: bars, then the discovery caches (own manager, #583)` |
| **CLI** | `python tick_index_cli.py rebuild` / `python bar_index_cli.py rebuild [--no-caches]` |
| **Purpose** | Rebuild index in case of inconsistencies |

> ⚠️ Normally not needed - the import updates indices automatically.

Each rebuilds an index from the files that are there and changes nothing in the archive. The bar
index's rebuild then also recomputes every discovery cache, which takes minutes; `--no-caches`
leaves them alone. The other `🔄 Rebuild index: …` entries do the same for the stores the
`store_cli.py` catalog owns — `discovery_caches` among them, whose INDEX is rebuilt there and
whose caches are recomputed only by `🔍 Disc - Cache: Rebuild All`.

### Bar Import / Render

| | |
|---|---|
| **VS Code** | `📥 Bar Render --all` · `📥 Bar Render kraken_spot` |
| **CLI** | `python bar_index_cli.py render BROKER_TYPE` · `python bar_index_cli.py render --all` |
| **Purpose** | Re-render bars for a broker type or all |

**Flags:**
- `BROKER_TYPE` — Render a single broker type (e.g. `mt5`)
- `--all` — Render all broker types from `market_config.json`

Each bar file is replaced only once its new version is written and verified, and files without a
source (a symbol without ticks, a timeframe no longer in `render_timeframes`) are removed only
after every symbol rendered. A render stopped with Ctrl+C or SIGTERM keeps the previous bars of
every symbol it did not reach, rebuilds the bar index from the files that are there, and names the
command that finishes it. A hard kill skips that rebuild; its workers end with it — see [An
interrupted render](data_pipeline/data_import_pipeline.md#an-interrupted-render). Each symbol is
logged the moment it finishes.

> ⚠️ **Warning:** Can take a very long time with large datasets!
>
> Bar rendering runs symbols in parallel via `ProcessPoolExecutor`. Worker count is configured in `import_config.json` → `processing.bar_render_workers` (default: 2). Set to `1` for sequential mode.
>
> Each worker loads its symbol's complete tick history into RAM, so workers start only while
> their estimated memory fits `processing.bar_render_max_ram_mb`; a symbol larger than that
> renders alone. Should the OS still kill a worker, the run aborts with
> `A process in the process pool was terminated abruptly while the future was running or pending.`
> and the render names it as a likely out-of-memory end and the setting to lower — see
> [What one render worker holds](data_pipeline/data_import_pipeline.md#what-one-render-worker-holds).

---

## Quick Reference

| Task | VS Code Launch | CLI |
|------|----------------|-----|
| **Import data** (ticks + signals) | `📥 Import` · `📥 Import (Override)` | `data_index_cli.py import [--override] [--only ticks\|signals]` |
| **Data overview** | `📊 Tick Data Report: mt5` | `data_index_cli.py tick-data-report [broker_type]` |
| **Tick Index Status** | `📚 Tick Index: Status` | `tick_index_cli.py status` |
| **Gap check (all)** | `🔍 Disc - Data Coverage: Validate All` | `discoveries_cli.py data-coverage validate` |
| **Gap details** | `🔍 Disc - Data Coverage: mt5/EURUSD` | `discoveries_cli.py data-coverage show mt5 EURUSD` |
| **Volatility profile** | `🔍 Disc - Volatility Profile: mt5/USDJPY` | `discoveries_cli.py volatility-profile mt5 USDJPY` |
| **Extreme Moves** | `🔍 Disc - Extreme Moves: mt5/USDJPY` | `discoveries_cli.py extreme-moves mt5 USDJPY` |
| **Spread estimate** | `🔍 Disc - Spread Estimate: kraken_spot/ETHUSD` | `spread_estimate_cli.py show kraken_spot ETHUSD [--year 2021]` |
| **Spread estimate cache** | `🔍 Disc - Spread Estimate: Build Cache (all symbols)` | `spread_estimate_cli.py build [kraken_spot ETHUSD] [--force]` |
| **Discovery Cache Status** | `🔍 Disc - Cache: Status` | `discoveries_cli.py cache status` |
| **Discovery Cache Rebuild** | `🔍 Disc - Cache: Rebuild All` | `discoveries_cli.py cache rebuild-all` |
| **Generate Blocks** | `⚡ Generator - 40 Blocks mt5/USDJPY` | `generator_cli.py generate-blocks mt5 USDJPY --block-size 12 --count 40` |
| **Generate Profile** | `⚡ Generate Profile: mt5/EURUSD (volatility_split)` | `generator_cli.py generate-profile mt5 EURUSD --start ... --end ...` |
| **Generate All Profiles** | `⚡ Generate All Profiles (volatility_split)` | `generator_cli.py generate-all-profiles --mt5-start ... --kraken-spot-start ...` |
| **Start backtest** | `🔬 Run eurusd_3_windows_reference` | `strategy_runner_cli.py run <config>.json` |
| **Profile Run (single)** | — | `strategy_runner_cli.py run <config>.json --generator-profile <profile>.json` |
| **Profile Run (directory)** | `🔬 Generator-Profile Run: volatility_split/ folder` | `strategy_runner_cli.py run <config>.json --generator-profile <dir>` |
| **Live against backtest** | `🔀 Divergence Report: compare (prompt)` | `divergence_report_cli.py compare --deployment <id> --decision-timeframe D1 [--records <copy>]` |
| **Release against this tree** | `🔀 Divergence Report: aa (prompt)` | `divergence_report_cli.py aa --deployment <id> --release-tree <dir> --window <start>,<end>` |
| **A bot's deploy** | `🔀 Behaviour Comparison: compare for a deployment (prompt)` | `behaviour_comparison_cli.py compare --profile <path> --old-framework <rev> --new-framework <rev>` |
| **Two code stands** | `🔀 Behaviour Comparison: compare (prompt)` | `behaviour_comparison_cli.py compare --scenario-set <path> --old-framework <rev> --new-framework <rev>` |
| **Was a deploy checked** | `🔀 Behaviour Comparison: check (prompt)` | `behaviour_comparison_cli.py check --profile <path> --old-framework <rev> --new-framework <rev>` |

---

## Typical Workflow

```
1. Collect tick data (TickCollector on MT5)
         ↓
2. Import:          📥 Import (ticks and signals; 📥 Import (Override) re-imports)
         ↓
3. Build cache:     🔍 Disc - Cache: Rebuild All
         ↓
4. Check quality:   🔍 Disc - Data Coverage: Validate All
         ↓
5. Volatility profile: 🔍 Disc - Volatility Profile
         ↓
5b. Extreme Moves:  🔍 Disc - Extreme Moves
         ↓
6. Create scenarios: ⚡ Generator - 40 Blocks mt5/USDJPY
         ↓
7. Backtest:        🔬 Run eurusd_3_windows_reference
```

---

## Index Formats

The indices are stored in Parquet format (since v1.1):

| Index | File | Migration |
|-------|------|-----------|
| Tick Index | `ticks_index.parquet` | Auto from `.json` |
| Bar Index | `bars_index.parquet` | Auto from `.json` |
| Data Coverage Cache | `discovery_caches/data_coverage_cache/*.parquet` | Gap analysis |
| Extreme Moves Cache | `discovery_caches/extreme_moves_cache/*.parquet` | Extreme move scan |
| Volatility Profile Cache | `discovery_caches/volatility_profile_cache/*.parquet` | Volatility profile |

Old JSON indices are automatically migrated and backed up as `.json.bak`.

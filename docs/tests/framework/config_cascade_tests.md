# Config Tests (Cascade + Merge Utility + Loader Field Coverage)

The `tests/framework/config/` suite holds complementary test files:

- **`test_execution_config_cascade.py`** — black-box coverage of the 3-level
  scenario-set cascade. Drives `ScenarioConfigLoader.load_config()` against
  JSON fixtures and asserts the merged result on the produced `SingleScenario`. It also holds a
  scenario's own entry to its keys (#674): a misspelt block or field and a block that is no object are
  refused by name, and a disabled scenario is not read.
- **`test_deep_merge_list_merge.py`** — unit coverage of `deep_merge()` with a
  list merged by key. Drives the helper directly with in-memory dicts —
  no fixtures, no loader involvement. See [Deep Merge List-Merge Tests](#deep-merge-list-merge-tests) below.
- **`test_autotrader_loader_field_coverage.py`** — one property over the AutoTrader
  profile loader: every field of every config block is reachable from JSON. See
  [Loader Field Coverage](#loader-field-coverage) below.
- **`test_run_purpose_declaration.py`** — what a configuration declares about its runs
  (#576): both loaders read `run_purpose` and `description` (absent is `regular`; an
  unknown value and a misspelt top-level key are refused); a configuration in a user algo
  directory declares no purpose, whatever its value; neither moves a profile's
  fingerprints; and the folder rule — every configuration in the test folders declares
  `fixture`, the field-study profiles `certificate`, no production or observation profile
  anything else.
- **`test_data_home.py`** — where the operator's state lives (#598). See
  [The data home](#test_data_homepy--where-the-operators-state-lives) below.
- **`test_config_name_resolver.py`** — what a configuration file is called and which file a name
  means (#674). See
  [Naming a configuration](#test_config_name_resolverpy--what-a-configuration-is-called) below.
- **`test_scenario_log_prefix.py`** — the scenario log prefix is one plain name (#621): every
  backtest log's file name begins with it, so an empty value, a dot and a path are refused when the
  configuration loads rather than at the start of the first run.
- **`test_committed_data_origin.py`** — nothing kept in `configs/` or `tests/fixtures/` rests
  on external data (#561): no generator profile records `external` among its origin classes,
  and one without the field predates external data; no scenario set's window or warmup reaches
  an external file of the LOCAL archive. Where the archive holds no external data there is
  nothing to reach, and the scenario-set case skips saying so.
- **`test_config_variants.py`** — a file derived from a scenario set (#674). See
  [Configuration variants](#test_config_variantspy--a-file-derived-from-a-scenario-set) below.
- **`test_config_layers.py`** — every merge step names the configuration layer it lays (#674). See
  [Configuration layers](#test_config_layerspy--every-merge-step-names-its-layer) below.
- **`test_workspace_twin_reader.py`** — a shipped file and the operator's workspace copy, read in one
  place (#674). See [The workspace twin reader](#test_workspace_twin_readerpy--a-shipped-file-and-its-workspace-copy) below.
- **`test_value_layers.py`** — the layer that set each value of a loaded scenario (#674). See
  [The layer of every value](#test_value_layerspy--the-layer-that-set-each-value) below.
- **`test_replaced_values.py`** — what each merge step replaced, beside the layer map (#674). See
  [What each merge step replaced](#test_replaced_valuespy--what-each-merge-step-replaced) below.
- **`test_merge_rules.py`** — each configuration's table of merge rules against its models (#674). See
  [The merge rules](#test_merge_rulespy--how-each-key-is-merged) below.
- **`test_retire_warn_on_parameter_override.py`** — the one-time script that removes the retired
  override flag from a workspace `app_config.json`: only its line goes, a flag on a section's last
  line takes the comma before it and nothing else, a flag not on a line of its own is left to the
  operator, and a file without it is left alone.

| Item | Value |
|---|---|
| Suite path | [tests/framework/config/](../../../tests/framework/config/) |
| Cascade fixtures | [tests/fixtures/scenario_sets/cascade/](../../../tests/fixtures/scenario_sets/cascade/) |
| Loader-coverage fixture | [tests/fixtures/autotrader_profiles/loader_coverage/](../../../tests/fixtures/autotrader_profiles/loader_coverage/) |
| Variant fixtures | [config_variant_base_test.json](../../../configs/scenario_sets/backtesting/config_variant_base_test.json) (the base) · [tests/fixtures/config_variants/](../../../tests/fixtures/config_variants/) (its stress variant) |
| Pytest mark | `framework` (auto-applied via path) |
| Cascade doc | [config_cascade_guide.md](../../config_cascade_guide.md) — cascade architecture |
| user_configs/ doc | [user_configs_override_system.md](../../user_configs_override_system.md) — content-merge vs file-replace, the merge rules |
| Tracking layers doc | [performance_tracking_layers.md](../../architecture/performance_tracking_layers.md) — context for the sub-group case |

---

## Why Black-Box

The cascade implementation involves several private helpers
(`deep_merge`, `check_unknown_keys`, `validate_merged_config`, `BacktestCascade.merge_*`),
each of which is internal. Asserting against the **loader's public output** keeps
tests stable across refactors: if any internal helper changes shape, the assertions
still hold as long as the merged result is correct.

## Suite Coverage (execution_config lane)

| Test | What it verifies |
|---|---|
| `test_app_defaults_apply_when_no_overrides` | Level 1 baseline — app_config defaults reach the scenario when neither global nor scenario override |
| `test_global_overrides_app_defaults` | Level 2 — scenario-set `global.execution_config` overrides app defaults per-key, untouched keys stay inherited |
| `test_scenario_overrides_global_and_app` | Level 3 — `scenarios[i].execution_config` overrides global which already overrode app — 3 levels deep |
| `test_sub_group_per_key_merge` | #137 — nested `performance_tracking` sub-group merges per-key: scenario overrides `worker_decision_tracking`, `tick_loop_profiling` is inherited from global |
| `test_unknown_key_hard_fails_with_provenance` | Safety net — typo in `global.execution_config` raises `ValueError` with full provenance string, before any merge happens |
| `test_a_misspelt_global_section_hard_fails_rather_than_read_as_absent` | The section names under `global` are checked too: `execution_confg` raises `Unknown keys in global`, where it used to load with its whole block silently not applied |
| `TestAnOrderHasLatency` | An order's inbound latency is at least 1 ms and its greatest no less than its least (#460): a set asking for 0 ms, globally or for one scenario alone, refuses to load and names the key, the value and the reason; so does a greatest below the least; 1 ms loads; the app default is held to the same rule, and a simulator built directly refuses 0, a negative value and an inverted range too |

## Fixtures (conftest.py)

Each fixture is a self-contained scenario-set JSON with one scenario. The
scenario carries the minimum required fields (`scenario_name`, `symbol`, `data_broker_type`,
date range) but no real tick data — the loader only merges, it does not load market
data. This keeps fixtures small and review-friendly.

| Fixture | Purpose |
|---|---|
| `no_overrides.json` | Empty `global.execution_config` and empty `scenarios[0].execution_config` |
| `global_overrides_app.json` | `global` sets `parallel_workers` + `tick_processing_budget_ms` |
| `scenario_overrides_global.json` | `global` + scenario both set values; scenario must win for its keys |
| `sub_group_per_key_merge.json` | `global.performance_tracking` sets both switches, scenario overrides one |
| `unknown_key_typo.json` | `global.execution_config.parallel_workerz` (typo) |

## Scope Boundaries — Other Lanes

This suite covers only the **`execution_config` lane**. The cascade applies to four
additional lanes with the same pattern:

| Lane | Levels | Special |
|---|---|---|
| `trade_simulator_config` | 3 (app → global → scenario) | atomic `balances` key (replace, not merge) |
| `order_guard` | 2 (global → scenario) | per-key merge |
| `stress_test_config` | 2 (global → scenario) | per-key, nested injection settings |
| `strategy_config.workers` | 2 (global → scenario) | per-worker-instance + per-parameter merge |

These lanes are equally critical but not exercised here. A follow-up suite
(planned, not yet scheduled) extends the same fixture/black-box approach to them.

## When to Touch This Suite

- **Cascade behavior changes** (`deep_merge`, `validate_merged_config`, the loader merge logic) — re-run, expect green
- **New `execution_config` keys added** — extend `test_app_defaults_apply_when_no_overrides` with an assertion for the new default
- **New nested sub-groups inside `execution_config`** — add a fixture and test analogous to `sub_group_per_key_merge`
- **Cascade extended to a fourth level** — fundamental redesign, the test approach generalizes but assertions need rework

If you change the cascade and these tests stay green, the merge mechanic is intact.
If they fail, the failure message points at the exact level + key that broke.

---

## Deep Merge List-Merge Tests

Unit-style coverage of `deep_merge` with a `MergeByKey` rule — the
identifier-based list-merging feature used by the market config loader to
key broker entries by `broker_type`. Tests live in
[`test_deep_merge_list_merge.py`](../../../tests/framework/config/test_deep_merge_list_merge.py).

| Test | What it verifies |
|---|---|
| `test_a_list_without_a_rule_is_replaced` | Without a rule, a list is replaced wholesale |
| `test_list_merge_by_id_overrides_matching_field` | Matching entries are deep-merged per field — base fields preserved when override is partial |
| `test_list_merge_preserves_base_only_entries` | Base entries with no override match stay intact |
| `test_list_merge_appends_override_only_entries` | New entries declared only in override are appended |
| `test_missing_identifier_in_override_raises` | Override entry missing the identifier hard-fails with a `ValueError` |
| `test_nested_dict_inside_list_entry_deep_merges` | Nested dicts inside a matched entry merge per-key (e.g. `broker_transport.poll_interval_ms`) |
| `test_an_atomic_rule_works_beside_a_keyed_one` | An `ATOMIC` key and a list merged by key work in one table |
| `test_inputs_are_not_mutated` | `deep_merge` contract — base and override dicts are not modified |

If `deep_merge` is touched and these stay green, the list-merge feature is intact.
When another configuration merges a list by key, add a fixture-free
unit test here mirroring the brokers pattern.

---

## `test_merge_rules.py` — How Each Key Is Merged

A cascade unit declares the merge rule of its keys in one table. The danger is a new field nobody
decided on: a mapping that gathers entries from two layers where it should be replaced, as an
account's balances would. The tests walk the models behind the backtest's blocks, a profile, the
market configuration and the app configuration, into the entries of a mapping and of a list merged by
key.

| Group | What it pins |
|---|---|
| `TestEveryTableIsComplete` | every free mapping and list has a rule and every rule names one; a rule fits what its field holds; a rule that changes the merge names a key that stands in one place only, because the merge matches names; a key in several tables has one rule; the walk itself sees a new field and refuses a type it cannot place |
| `TestTheUnitsNameTheirLayers` | each unit names the layer order its records use |
| `TestTheRulesReachTheMerge` | only a mapping replaced whole is matched by name; a list's rule leaves a mapping of the same name deep; workspace `balances` replace the shipped ones in `app_config.json` |

That every merge laying a file or a block (`base_layer`, `merge_layer`, a twin read with layers) is
given a table is held by `test_config_layers.py`; a step that sets single values needs none.

---

## Loader Field Coverage

Guards ONE property of `load_autotrader_config`: **every field of every config block is
reachable from JSON.** Tests live in
[`test_autotrader_loader_field_coverage.py`](../../../tests/framework/config/test_autotrader_loader_field_coverage.py).

The gap it closes is invisible from outside. A field can be declared in the Pydantic model,
mirrored in `app_config.json`, allowed through `check_unknown_keys` and read at runtime
— and still never be transferred by the loader. A profile that sets it then passes validation
and is silently ignored. Two fields were in exactly that state, each since its own feature
shipped: `cold_start.book_drift_interval_ticks` and `clipping_monitor.warn_above_ratio`. Both
happened to equal their model default, so nothing looked wrong. Same shape as the `dry_run`
near-miss (#304): declared, documented, parsed, read by nothing.

The loader now builds each block from its raw dict as a whole (`Model(**raw)`) instead of
field by field, which removed a THIRD copy of every default (model, config file, loader
fallback) and makes forgetting a field impossible.

| Test | What it verifies |
|---|---|
| `test_every_field_of_every_block_is_reachable_from_json` | The property itself — a profile value differing from the default arrives, for every field of every block. The field list is DERIVED from the models |
| `test_the_two_fields_that_were_actually_lost` | Named regression for the two real cases. A generic failure says "something is unreachable"; this says which |
| `test_the_mock_auto_disable_still_wins_when_the_profile_stays_silent` | The other half of the provenance rule — a profile that says nothing still gets the mock auto-disable for drift audit / reconciliation / API monitor / state persistence. The operator alerts auto-disable too, but their defaults are already off, so a silent profile would prove nothing here: [Operator Alerts Tests](../autotrader/operator_alerts_tests.md) switch the defaults on first |

**The field list is never written down in the test.** A static fixture would have to be
extended for every new field, which is the maintenance trap the test exists to close — so it
must not reproduce it. Values are generated per type: another `Literal` member, another enum
member, the negated boolean, a shifted number, a suffixed string. The derivation goes as deep
as the blocks do: a nested block is probed field by field, starting from the default its PARENT
gives it (the Telegram retry ladder waits 2 s where the ladder's own default is 1 s), and a
dict of blocks — the Telegram `endpoints` — gains a key the defaults do not hold. A field whose
type no probe covers fails the test by name, so the guard cannot go blind to it.

## Price Formation Declared (`test_price_formation_declared.py`)

`price_formation` decides whether a traded price exists and therefore what a bar is rendered
from. It is a **required** field on every broker entry with no default, because a default is
how the next broker silently inherits the wrong price basis — which is the defect the field exists
to remove.

That only holds while nothing supplies one by accident, so it is asserted rather than trusted.

| Test | What it verifies |
|---|---|
| `test_an_entry_without_it_is_refused` | The refusal itself — without it the field would be advisory |
| `test_an_unknown_value_is_refused` | Only the two structures exist; a typo must not become a third |
| `test_every_broker_resolves_to_a_known_structure` | Every configured broker declares it, read through the manager the way production reads it |
| `test_the_two_shipped_venues_are_declared_correctly` | Kraken order-driven, MT5 quote-driven, pinned by name |

**Why the last one is pinned by name rather than left generic:** on current data a swapped
declaration would change nothing at all — Kraken resolves to the midpoint because `bid == ask`,
MT5 because its zero falls back — so the error would stay invisible until the first file with a
real spread arrives, and then change every bar at once.

Background: [Market Model](../../architecture/market_model.md).

## Trading Model Declared (`test_trading_model_declared.py`)

`trading_model` — spot or margin — decides the account model, which no two accounts of one
composite may differ in (#615). It used to default to margin, so a broker entry without it traded
as margin unnoticed; it is now **required**, like `price_formation`, and asserted rather than
trusted.

| Test | What it verifies |
|---|---|
| `test_an_entry_without_it_is_refused` | An entry without it fails at load instead of resolving to margin |
| `test_an_entry_with_it_loads` | Both models load and carry through untouched |
| `test_every_broker_resolves_to_a_trading_model` | Every configured broker declares it, read through the manager |
| `test_the_two_shipped_venues_are_declared_correctly` | Kraken spot, MT5 margin, pinned by name |

## Server Clock Declared (`test_server_clock_declared.py`)

`server_clock` is the rule the importer converts a venue's own timestamps to UTC with. It is
required on every broker entry for the same reason as `price_formation`: a default is how the next
broker's ticks would be converted by another venue's clock. MT5's clock stood in the import config
as a fixed number for months, and every tick recorded in US winter was stored one hour early.

| Test | What it verifies |
|---|---|
| `test_an_entry_without_it_is_refused` | Price formation alone does not load — the clock has to be stated too |
| `test_a_clock_needs_both_halves` | A zone without its hours, or hours without a zone, is not a rule |
| `test_every_broker_resolves_to_a_clock` | Every configured broker declares one, read through the manager the way the importer reads it |
| `test_the_two_shipped_venues_are_declared_correctly` | Kraken `UTC`/0, MT5 `America/New_York`/7, pinned by name |

The conversion itself is tested in [Server Clock Tests](server_clock_tests.md).

### When to Touch This Suite

- **A new config block on `AutoTraderConfig`** — nothing to do; it is discovered automatically
- **A new field on an existing block** — nothing to do, same reason
- **A field type the generator cannot vary** (a list, a dict of plain values) — the first test
  names it; extend `_probe_value` or the dict branch of `_probes`
- **A value some block refuses by design** (`abort` for the Telegram ladder) — add it to
  `_REFUSED_PROBES`, so the probe takes another
- **A string a block takes only from a vocabulary** (`state_frames.cadence_timeframe` names a
  timeframe, which `<default>_probe` never does) — add its dotted path and another value of the
  vocabulary to `_VOCABULARY_PROBES`
- **A new mock-auto-disable resolution** — add it to the third test when its default is on;
  when it is off, pin it where the default can be switched on first, as the operator alerts do


## `test_data_origin_registry.py` — what an identity MEANS here

Guards the judgement the provenance contract rests on
([`data_provenance.md`](../../architecture/data_provenance.md)). The distinction under test is
between the two evidence grades rather than between the classes: `production` resolved from a
producer's own stamp and `production` resolved from a claim we recorded are the same word and a
different fact, and only the second one is a sentence somebody wrote.

| Group | What it pins |
|------|-------------|
| `TestAStatedIdentityIsJudgedByItself` | a registered identity is `stamped`; an unregistered one does **not** fall back to an attestation |
| `TestAFileWithoutAnIdentityFallsToTheClaim` | the boundary is inclusive, does not cross archives, and an unreadable version matches nothing |
| `TestTheDefaultAnswerIsUnknown` | an empty registry and a malformed block both resolve to `unknown` |
| `TestTheRegistryRefusesAFileItCannotTrust` | an unknown class or a typo'd key fails at parse time, not as an unexplainable answer later |
| `TestTheTrackedFileIsSafeByItself` | the repository's own registry admits nothing for measurement — a fresh clone cannot silently pass production data |
| `TestAClaimIsBoundToOneArchive` | a claim reaches the archive it names and no other; a scope naming neither archive or both is refused when the registry loads |

The last group exists because the scope was first written beside tick archives alone. A signal
envelope carries neither a `broker_type` nor a `data_format_version`, so a claim keyed on those
covered one archive and matched nothing in the other — present, and unable to fire.


## `test_config_comments.py` — a comment is no value of a run

A file explains itself with `_comment`, and two runs with equal settings must not read as two
configurations because one file says why. Each test loads one configuration twice, plain and with a comment
in every object of it, and holds the two runs against each other.

| Group | What it pins |
|------|-------------|
| `TestAScenarioSetWithComments` | a set with a comment in every object loads and names the same rendered document, the same layer per value and the same `param_hash`; its own `config_id` differs and its frozen copy keeps the comments; a misspelt key beside a comment is still refused, and so is a file that is no object; a Profile Run reads the set the same way |
| `TestAStressVariantWithComments` | a variant and its base, both with comments, name the same rendered base and the same stress test |
| `TestAProfileWithComments` | the same for an AutoTrader profile: the rendered document, its layers, the strategy and the operational hash |
| `TestASweepSpecWithComments` | a sweep spec with a comment in every object loads, its grid included |
| `TestTheCommentsAreDroppedAtEveryDepth` | only the comments go, below a dict and inside a list; the input stays as it was |


## `test_app_config_strictness.py` — a key the file declares and no model knows

The mirror of the loader coverage suite above. That one asks whether every field a MODEL declares
is reachable from JSON; this one asks whether a key the FILE declares and no model knows is
refused rather than dropped.

It was not. `AppConfig` and its whole tree inherited a plain `BaseModel`, whose default is
`extra='ignore'`, so a section added to `app_config.json` but never declared in the model was
allowed through, merged, and read by nobody — invisible from every side, because the file looks
configured and validation passes. Same shape as the `market_config.json` gap that
`StrictConfigModel` was written for.

| Group | What it pins |
|------|-------------|
| `TestEveryAppConfigModelRefusesAnUnknownKey` | every model reachable from `AppConfig` forbids extras; a misspelled section and a misspelled nested key both raise; the retired `warn_on_parameter_override` is refused like any unknown key (#674); the real config still loads |
| `TestAConfigFileMayStillExplainItself` | `_comment` and `_comment_<what>` pass at every level — they are how a config file documents itself |

Two properties are deliberate and will look like omissions otherwise. The model tree is **walked**,
never listed, because a fixture naming today's models would be the maintenance trap the suite
exists to close. And **one model is exempt by name**: `TradeSimulatorDefaults` is the base layer of
a three-level cascade whose dict the application itself writes to at runtime
(`autotrader_data_preparer` injects `account_currency`), so making it strict would refuse a key we
add ourselves. Whether that key should become a declared field is a design question, and the
exemption names it rather than hiding it.


## `test_host_identity_manager.py` — the installation's minted identity

Every run header states the `host` it ran on (#551). A hostname cannot be that identity, because
the container's hostname changes on every rebuild. So `HostIdentityManager` mints one on the
first start that asks — `h_` plus six random characters of `[a-z0-9]` — writes it to
`user_configs/host_identity.json` and reads it back unchanged ever after. A reader that writes nothing,
the health route, asks `read_host_id` instead: it never mints and never refuses, and a missing or broken
file reads as None (`TestAReaderNeverMintsAndNeverRefuses`).

The refusal is what this file exists for. A manager that quietly minted a new identity over a
broken file would pass every other test here, and from that moment every run from the same
machine would claim to come from a different one, with nothing anywhere saying so.

| Group | What it pins |
|------|-------------|
| `TestAMissingIdentityIsMintedOnce` | the mint writes the minted shape with a UTC `minted_at`, announces itself once naming the file, leaves no temporary file, and a second start reads the same id instead of minting again; an existing identity is read as it is, without a warning, and a `_comment` key beside it is allowed |
| `TestTheAnswerIsCachedPerProcess` | the file is read once per process, and the cache is keyed on the file, so a test's temporary file never answers for the real one |
| `TestABrokenIdentityRefusesAndIsNeverReMinted` | an empty, truncated, non-object, unreadable or non-text file, a missing or malformed field, the test id on disk and an unknown key all raise `HostIdentityError` naming the file — and the file is left byte for byte as it was; a refusal is not cached, so the start after the file is restored reads it |
| `TestIsolationStatesTheTestIdentity` | under config isolation the declared `test` id is returned and nothing is read or written, and `test` can never pass for a minted id |
| `TestTheMintIsFirstWriterWins` | when another process publishes first, its identity is kept rather than replaced; a filesystem without hard links still mints, through a plain rename |
| `TestTheMintedShapeIsOneDefinition` | the pattern a refusal shows and the alphabet the mint draws from accept the same characters |

Every test runs against a file under pytest's `tmp_path`, with isolation switched off by the
test itself. The operator's own `user_configs/host_identity.json` is never read.

**Why first-writer-wins rather than a plain rename:** the id is written into a run header the
moment it is read. Two processes minting on the same first start would, with a rename, leave the
earlier one's runs naming an identity the file no longer holds. The mint therefore writes a
temporary file and hard-links it to its final name, which fails when the file already exists.

## `test_config_name_resolver.py` — what a configuration is called

A run is started from a name, and file names repeat. Taking the first file that fits would run one
the command did not name, so the search answers only where one file fits (#674).

| Group | What it pins |
|------|-------------|
| `TestTheNameOfAFile` | every way to write a path gives one name, and two files of one file name have two; a file in the data home is named below it, a code tree inside the home below itself, so a deploy into a new release folder changes no name; a linked folder keeps its name in the project; a file outside both is named by its file name |
| `TestTheFileOfAReference` | a full name, a partial path and a file name find the same file; several files are refused with all of them listed — by their whole path outside the project — and one folder more tells them apart; only whole folder and file names fit; a file reached through a link as well is one file; an absolute path is never searched for; a file written or removed after the search is noticed; the data home is asked before the project; a caller that has just walked hands its files over, and only those under a root count |
| `TestBothLoadersAskIt` | a scenario set and a sweep spec named twice are refused; a shipped file in a sub-folder is found by its file name |
| `TestTheWalkKeepsItsOrder` | the folders read at once come back in the order of a plain walk, hidden, bytecode and linked folders left out |

One check over the shipped files: every base a sweep in `configs/sweeps` names is exactly one file.

## `test_data_home.py` — where the operator's state lives

A deploy on a server is a restart into another code tree, and the new tree has to find what the
old one wrote: the carry-over, the records, the workspace. One environment variable,
`FINIEX_DATA_HOME`, names the directory all of it lives under; unset, the working directory is
the home and every path stays exactly as configured (#598). The danger is a path nobody routed
through the home: it stays in the code tree, and the first deploy starts it empty without a word.
Two of the tests here are guards against exactly that, and they need no list of what to check —
a store or a workspace file added later is covered the moment it exists.

| Group | What it pins |
|------|-------------|
| `TestWithoutAHome` | with the variable unset a path is returned as configured — the same string or `Path`, relative — and the workspace is `user_configs/`; the boot line says the variable is not set |
| `TestWithAHome` | a relative path moves under the home and keeps its type, an absolute one stands for itself, the workspace lies under the home, and a relative strategy file is looked up in the home first and in the tree second |
| `TestARefusedHome` | a home that is not an existing directory is refused and NOT created, and a relative value is refused — a relative home would move with the working directory |
| `TestTheStoresLieInTheHome` | in a fresh process with the variable set, every store root and index of the catalog lies under the home except the committed stores and the machine-wide activity list, which must not; and the app config override is read from the home's workspace |
| `TestNoSecondWorkspacePath` | no module but `data_home.py` spells a path into `user_configs/`; docstrings and enum labels are passed over |

The two store tests run in a subprocess on purpose: the session's own isolation fixtures patch the
getters this file has to see unpatched. The suite itself clears `FINIEX_DATA_HOME` at start
(`tests/conftest.py`), so a home named in a developer's shell never receives a test's records.

## `test_config_variants.py` — a file derived from a scenario set

A variant names a scenario set as its base and changes only the sections its kind allows: a sweep
spec its strategy, a stress variant its stress test (#674). The danger is a variant that quietly
changes more than its kind says, or a run that cannot name the base it came from. The base is a
shipped fixture set of two short USDJPY windows, the second with a stress block of its own; its
stress variant rejects every open. Variants built to be refused are written into `tmp_path` per
test.

| Group | What it pins |
|------|-------------|
| `TestEveryKindDeclaresItsSections` | every kind declares sections a scenario set cascades and has its file model; a stress variant file's model holds exactly its kind's sections, a sweep spec's none (its grid reaches its section); the stress variant and a sweep combination, applied to the base, change nothing outside their kind's sections — the declaration held in both directions; no kind run as one backtest of its base may change the strategy, since its record carries the base's `param_hash`; a file is read as the kind it is, a sweep spec as a sweep |
| `TestAStressVariantRunsItsBase` | the stress block is laid over every scenario and wins key by key, a base scenario's own seed kept; the run is named by the variant file and keeps its base's purpose; the base is named by the two ids a backtest of it records, both frozen in the run-config store; the rendered document carries the `variant` block, and a set run as it is carries none |
| `TestARefusedVariant` | a section the kind does not allow; a base that is a stress variant, a sweep spec or a variant of a kind nobody declared; a base that is missing, no scenario set or a file name several files have; an undeclared `variant_kind`, and a misspelt `variant_kind` key told how to declare it; a misspelt top-level or stress key, and a value of the wrong shape refused in one line; a sweep spec given to the single run; a variant given to a Profile Run; a sweep whose base is a variant, missing or no scenario set |
| `TestAStressVariantRun` | the scenario-set runner runs a variant file as it runs a set; the base and its variant run as short backtests: the base trades and has nothing rejected, the variant executes nothing and has its opens rejected; the variant's header names the variant file, and its `config_id` is the variant and its base together, frozen as one document; its row in the run-config store carries the base's `param_hash` and `scope_hash`; its frozen `variant` block names exactly the ids the base's own run recorded |
| `TestASearchRegistersNothing` | a set and a variant found by name leave no record: only a run enters the store's history, a variant with its base |

## `test_config_layers.py` — every merge step names its layer

Each pipeline lays the members of `ConfigLayer` in a declared order, and a merged value is only
explainable while every merge step says which layer it lays (#674). The danger is a step that merges
past the declaration — a direct `deep_merge`, a layer named out of order, a new layer nobody lays.
The test reads the source of `python/` with `ast` and holds it to the lists; it runs no loader. Two
lists in the test name the exceptions with their reasons, and both may only shrink: the steps that
lay a layer without the merge walk (a component's parameter defaults), and the twin reads of files
that are no layer of a run's configuration.

| Group | What it pins |
|------|-------------|
| `TestTheWalk` | the walk found a call of every step that names a layer (`base_layer`, `merge_layer`, `fill_layer`, `record_layer`), twin reads with and without layers, and the declared writers, so no check passes on nothing |
| `TestEveryMergeStepNamesItsLayer` | `deep_merge` is called only by the merge walk and once by the twin reader; every merge of a file or a block is given the merge rules; the reads without layers are exactly the declared ones; every declared writer is still defined and called |
| `TestEveryLayerIsListedAndNamed` | every member stands in a pipeline's list and is laid by some step; the stored values the carry-over check records never move; every layer has words of its own; a twin read's layers are file layers, and the bottom of every pipeline's order, what the start resolves and a flag are not |
| `TestTheStepsFollowTheirOrder` | every block has its cascade method and every method its block; each method lays its layers in its block's order, and the AutoTrader profile's cascade in the session's; `VARIANT` stands exactly under the blocks a variant kind may change; a twin is laid directly over its shipped file |
| `TestTheWorkspaceLayers` | `is_workspace()` holds exactly the layers a twin read lays, and no shipped file reads as one |

## `test_replaced_values.py` — what each merge step replaced

Beside the layer of every value, the merge keeps the value and the layer each step wrote over, so the
display at a run's start can say what a value overrides or that it repeats it (#674). The danger is
an entry that names the wrong layer below, one left standing for a value that is no longer one, or a
merge whose values change because it records.

| Group | What it pins |
|------|-------------|
| `TestTheMergeKeepsWhatItReplaced` | a step keeps the value and layer directly below; a new key, a filled empty dict and a value turned into a dict keep nothing; a subtree written whole forgets what was kept under it; an atomic key is one value; a list entry keeps its fields and never its identifier; a value written outside a merge drops what was kept; the values are those of a merge that records nothing |
| `TestTheTwinReadKeepsWhatTheWorkspaceReplaced` | the twin read keeps the shipped value each twin value replaced; a block traced from the file keeps what the twin replaced under it |
| `TestTheLoadersCarryIt` | a scenario carries what its entry replaced in `global`; a sweep's grid value keeps nothing below it; every shipped profile keeps only entries whose layer differs from the value's, and an app-config entry names the layer the traced defaults hold; every shipped set's entries name values of their scenario |

## `test_workspace_twin_reader.py` — a shipped file and its workspace copy

A configuration file the application ships may have a twin of the same name in the operator's
workspace, and `read_with_workspace_twin` reads both for every loader (#674). The danger is a twin
that decides a test's outcome, a broken file reported without its path, or a loader that hands on a
merge where a reader needs the two files apart. The files are written into `tmp_path`; the session's
isolation is lifted for the reader alone where a test needs the twin read.

| Group | What it pins |
|------|-------------|
| `TestTheRead` | without a twin the shipped file stands alone, as a copy; a twin is laid over it key by key, with or without layers; the default twin is the workspace copy of the same name; lists named by a key merge element by element |
| `TestIsolation` | an isolated configuration leaves the twin out; a loader that does not honour isolation reads it anyway |
| `TestAMissingOrBrokenFile` | a missing shipped file reads nothing further, or reads as empty under its twin where the loader says so; broken JSON in either file is refused with that file's path, as an error a `ValueError` handler still catches |
| `TestTheLoadersKeepTheLayersOfTheirRead` | `get_value_layers()` of the app and the market configuration names the file each loaded value came from, out of the same read as the configuration; without a twin it names the shipped file; a missing shipped file is refused |

## `test_value_layers.py` — the layer that set each value

The backtest cascade records which configuration layer set each value of a scenario's blocks
(#674). The danger is a record that disagrees with the values: a value without a layer, a layer
for a value that no longer exists, a layer the block's order does not list, or a merge that
changes a value because it records. The walk's cases are built in the test; the loaded cases read
every shipped scenario set and variant file through the real loader.

| Group | What it pins |
|------|-------------|
| `TestTheWalk` | a merge that records gives exactly the values of one that does not — nested, atomic, a dict replaced by a scalar and back, an empty dict, a list merged by its identifier; a value the override sets takes its layer and the rest keep theirs; an atomic key, a replaced subtree, an empty dict that gets values and an empty override each leave the record they should; a list entry is addressed by its identifier; neither input changes; an empty block holds no value |
| `TestAValueWrittenOutsideAMerge` | `record_layer` replaces what stood at and under its path, and a value that stood on the way |
| `TestTheLayersOfAModelsBlock` | `trace_layers` takes a value's layer from the file's record and calls a value no file sets `CODE_DEFAULT`; an atomic key takes the highest layer at or under it; an empty dict the file sets is the file's, and claims none of the values the model fills in under it |
| `TestTheTwinReadNamesEachValuesFile` | a twin read names the twin for what it holds and the shipped file for the rest; an isolated read names only the shipped file; a read without layers names none |
| `TestEveryLoadedScenarioCarriesItsLayers` | every scenario of every shipped set and variant file, and of a Profile Run, carries a record for each block, with exactly its values and only layers its block's order lists; a balance the Profile Run seeds makes `balances` `RESOLVED`; a scenario value, a `global` value and an app default are told apart; a stress variant lays `VARIANT` over its block and changes no other block's record; a sweep combination's grid value is `VARIANT`; the cascade hands back a block its caller owns |

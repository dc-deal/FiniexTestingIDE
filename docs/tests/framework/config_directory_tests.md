# Config Directory Tests

`tests/framework/config_directory/test_config_directory.py` — the directory of every configuration
file that can start a run (#554): `python/framework/config_directory/`.
`test_config_directory_views.py` beside it covers the console views over the same model
(`reporting/console/config_directory_summary.py`), `test_config_conflicts.py` what the directory says
about a file no run accepts and how it lists a stress variant (#674), and `test_config_layer_listing.py`
the listing on request of every value with its layer (`config_directory_cli.py layers`, #674). The routes
over it are
[API Endpoint Tests](api_endpoint_tests.md#directory-routes-test_directory_endpointpy).

## Why this suite exists

The scenario listing it replaced had four properties a directory must not have, and each is
pinned from the side it failed on: it WROTE the run-config store (a RECORD) on every read, so a
half-finished file became a permanent version; a file that did not parse vanished without a word;
AutoTrader profiles were not in it at all; and it paid a full loader pass per file. Every test
builds its own tree under `tmp_path` and points the directory at it through the same getters the
real one reads (`ConfigTreeRoots` in `tests/shared/`), so nothing here reads the operator's files.

## What Is Tested

### `TestWhatAFileDeclares`

| Test | Description |
|------|-------------|
| `test_a_scenario_set_counts_its_disabled_scenarios_as_declared` | declared 3, enabled 2; symbols, brokers and market types come from the ENABLED scenarios |
| `test_the_strategy_is_the_one_the_cascade_resolves` | a scenario overriding its decision logic shows both — through the loader's own `BacktestCascade.merge_strategy_config` |
| `test_a_profile_is_one_unit_with_its_live_facts` | bot id, adapter, declared `dry_run`; no adapter means the loader's default `mock`, no `dry_run` means the broker decides; the row's name is its path in the project |
| `test_a_mock_profile_names_the_broker_whose_archive_it_replays` | a profile's `data_broker_types` follows `scenario_settings.data_broker_type` where declared, else its `broker_type` — the rule `AutoTraderConfig.get_data_broker_type` applies to the loaded config |
| `test_a_broker_the_market_config_does_not_know_is_unknown_not_a_crash` | market type `unknown` |
| `test_a_file_says_what_its_runs_are_for_and_why_it_exists` | #576: a set and a profile serve their `run_purpose` and `config_description`; a file that declares nothing is `regular` |
| `test_a_purpose_declared_in_a_users_own_file_is_an_unreadable_row` | a file in a user algo directory always runs as `regular`: declaring any purpose there makes its row `unreadable`, and the reason says so |
| `test_an_unknown_purpose_is_an_unreadable_row` | a misspelt `run_purpose` makes the row unreadable, with the allowed values in `reason` — the refusal a run would meet |
| `test_what_a_file_does_not_say_is_null_and_never_an_empty_text` | #582: a set, a profile and a broken file that declare as little as they can serve no empty text, their scenarios included |
| `test_the_declared_purposes_hold_an_unreadable_file_without_one` | what a run-index rebuild hands its older headers: a file that cannot be read is there with no purpose, so no other file of its name answers for it |

### `TestAFileBeingEditedIsARowNotAnError`

| Test | Description |
|------|-------------|
| `test_broken_json_is_an_unreadable_row_with_its_line` | `unreadable`, the reason names the line |
| `test_a_marker_with_the_wrong_shape_is_unreadable` | a `scenarios` that is not a list |
| `test_json_that_is_no_configuration_is_not_served` | an analysis result beside a strategy is not a row |

### `TestEveryFileIsItsOwnRow`

| Test | Description |
|------|-------------|
| `test_three_files_of_one_name_are_three_rows` | a row is keyed by its path in the project (#674); no copy hides another |
| `test_a_set_and_a_profile_of_one_name_are_both_readable` | the former conflict of the two kinds is none |
| `test_files_outside_the_project_sharing_a_name_are_one_unreadable_row` | their name holds no folder; the reason says how many and serves no path |
| `test_no_row_carries_an_absolute_path` | readable, broken or refused by the operating system, a row never says where on disk the project lies |

### `TestWhatACommandLineMayWrite`

| Test | Description |
|------|-------------|
| `test_a_whole_name_or_a_file_name_only_one_file_has` | `name_of` answers with the whole name; None for no file |
| `test_a_file_name_two_files_have_is_refused_naming_both` | `AmbiguousConfigNameError` lists both paths |
| `test_a_file_outside_the_project_does_not_win_its_name` | its file name is also its whole name, and another file of that name still makes it ambiguous |
| `test_a_name_that_names_no_single_file_is_a_failed_result` | `validate` reports an unknown and an ambiguous name and still loads the others |

### `TestTheCacheReadsOnlyWhatChanged`

| Test | Description |
|------|-------------|
| `test_an_unchanged_file_is_not_read_again` | a second walk parses nothing |
| `test_a_changed_file_is_read_again_and_a_deleted_one_disappears` | only the changed file is parsed |
| `test_a_new_logic_version_reads_everything_again` | the base class's code check turns into a re-read |
| `test_within_the_freshness_window_nothing_is_walked` | served from memory; `refresh` walks at once |
| `test_a_read_writes_nothing_but_its_own_cache` | every file written lies under the cache root |

### `TestTheRunsAreJoinedFromTheRunIndex`

| Test | Description |
|------|-------------|
| `test_each_file_counts_the_runs_of_its_own_pipeline` | matched on `configuration_name` AND run type — an AutoTrader session naming a set's file is not a run of that set; a file that never ran counts 0 |
| `test_the_detail_lists_its_scenarios_and_its_runs_newest_first` | scenarios read fresh with the cascade applied, run ids newest first |
| `test_files_of_one_name_count_their_own_runs` | a profile and its rehearsal of one file name |
| `test_a_run_index_not_rebuilt_yet_counts_no_run_instead_of_guessing` | an index without the column answers 0 |
| `test_the_detail_takes_the_exact_name_only` | None for a file name alone and for an unknown name, which the route turns into `config_file_not_found` |
| `test_the_newest_run_says_what_it_did` | the newest run's figures, outcome and counts come from the ledger through the run list's own join; a run the ledger does not know carries None, never a clean zero |

### `test_config_conflicts.py`

A conflict is a refusal said early, so it must be one the loader makes as well: every kind has a file
here that has it, the row names it, and the loader refuses the same file. A kind added without a file
fails the first test.

| Group | What it pins |
|------|-------------|
| `TestEveryKindOfConflict` | the files cover every `ConfigConflictId`; the row carries exactly that conflict and stays `readable`; the loader refuses the file; a file without one carries none, its notes included |
| `TestWhatAFileShowsByItself` | a scenario set names every refused section at once, a disabled scenario's not; a profile is held to its loader's keys; a key inside a block's own section is named with its place, in a stress test's event too; `features_beyond_venue` is held to its names; a `description` that is no text makes its own row unreadable |
| `TestOneFileNeverFailsTheList` | a base no file can have, a text no parser takes and `scenarios` written as null cost their own row only |
| `TestAStressVariantIsARow` | kind, base and name of its own, the rest its base's; the detail holds the base's scenarios; without a base no scenarios and no purpose; a file naming a base is a variant whatever else it holds, and shows no scenarios of its own; a kind that cannot run is told what the file says; a sweep named as a base is refused for what it is; a sweep spec is no row |
| `TestABaseIsReadAtEveryRefresh` | the variant's file does not move and its row does: a base edited, deleted, joined by a second file of its name, or lying outside every folder walked |
| `TestNoPathOfTheMachineIsServed` | a base written as an absolute path, and several outside the project, leave no absolute path in the list |
| `TestLookingAtAVariantWritesNoRecord` | `layers` and `validate` open no run-config store for a variant, whose base has the same ids as when a run freezes it |

### `test_config_directory_views.py`

The views only format, so what they can get wrong is what the operator reads.

| Test | Description |
|------|-------------|
| `TestTheList::test_a_long_name_is_never_cut` | the name is what `show` takes; the column is as wide as the longest name |
| `TestTheList::test_an_unreadable_file_is_listed_with_its_reason` | a broken file is a line in the UNREADABLE block, with its reason |
| `TestTheList::test_a_file_no_run_accepts_is_named_with_every_reason` | the REFUSED block names the file and each conflict, and no other file |
| `TestTheList::test_a_filter_leaves_out_the_refusals_of_the_other_kind` | `--kind` holds for that block too |
| `TestTheList::test_the_kind_filter_shows_only_that_kind` | `--kind` shows one kind |
| `TestOneEntry::test_a_profile_declaring_real_orders_says_so` | `dry_run: false` reads `FALSE — real orders` |
| `TestOneEntry::test_an_undeclared_dry_run_is_the_broker_default_not_false` | `null` is decided at session start, never shown as false |
| `TestOneEntry::test_a_variant_names_its_base` | `stress variant of <base>` |
| `TestOneEntry::test_a_variant_without_its_base_says_so_and_why` | a base that cannot be used is said, with the conflict |
| `TestOneEntry::test_an_unreadable_entry_shows_its_reason_and_nothing_it_cannot_know` | no run figures for a file that could not be read |
| `TestValidation::test_an_accepted_set_is_not_presented_as_runnable` | the parameter-name caveat stands even when every set passes |
| `TestValidation::test_a_refusal_shows_the_first_line_of_its_reason` | a refusal is one line, not a trace |

### `test_config_layer_listing.py`

The listing on request (#674): every value of a file the directory lists, with the layer that set it,
without a run. Each test copies shipped files into a tmp tree.

| Test | Description |
|------|-------------|
| `TestEveryValueWithItsLayer::test_a_set_lists_every_value_with_its_layer_and_what_a_step_replaced` | a global value names its layer and the app_config value it replaced; code defaults and the run-level settings are listed |
| `TestEveryValueWithItsLayer::test_every_value_the_run_would_record_has_its_line` | the rows are exactly the layer map a run of the file freezes, in its order, each with its layer |
| `TestEveryValueWithItsLayer::test_a_value_repeating_the_layer_below_reads_as_a_repeat` | a global value equal to the shipped default reads `repeats app_config.json as shipped` |
| `TestEveryValueWithItsLayer::test_a_scenario_narrows_the_set_and_keeps_its_own_values` | `--scenario` keeps one scenario and every value of the set itself |
| `TestEveryValueWithItsLayer::test_a_profile_lists_its_blocks_strategy_and_broker_entry` | the three sections of a rendered profile; a profile value over the shipped default names it |
| `TestEveryValueWithItsLayer::test_nothing_a_run_writes_is_written` | the run-config store and both run trees are as they were |
| `TestTheListingReads::test_what_every_scenario_shares_stands_once` | a two-scenario set prints a shared value once |
| `TestTheListingReads::test_an_override_and_a_code_default_read_as_such` | the note and the default's words |
| `TestTheCommand::*` | a listed file prints and exits 0; a file the directory cannot read exits 1 with its reason; an unknown file, a scenario asked of a profile and an unknown scenario exit 1 saying so; a defect in the code propagates instead of reading as a refusal |

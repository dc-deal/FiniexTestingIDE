# The run header

Every run writes one record before it does anything else: what the run is, what it was started
from, who started it and which code ran. It exists before the run has reported anything, so it
answers for a run that is still going and for one that died before its first report. This document
is the authoritative list of what a header holds — every key, what it means, and the label to show
it under.

**Not here:** what a run DID — its figures and its outcome — which the [run list](/api/v1/docs/runs)
joins from the record written at its close; and how to tell the kinds of run apart, which
[run kinds](/api/v1/docs/run-kinds) explains.

**Route**

```
GET /api/v1/reports/runs/{run_id}/header
```

An unknown run answers `run_not_found` (404). A run the index lists whose header file is missing
answers `run_header_missing` (404); if the run itself is gone, a rebuild of the run index drops its
row. A header that no longer matches its model answers `artifact_unreadable` (409), naming the
fields that failed.

## What a run records, and why an old one stays true

A run writes down, when it starts, what it used, and nothing rewrites that later — so an old run
keeps saying what it ran with even after the files it came from have changed. Where each part is
served:

| What the run used | Served as | Kept as |
|---|---|---|
| the code | `code_identity` on this header | the commits, plus the patch that restores an uncommitted change |
| the configuration it was given | `config_id` on this header; the content at [config](/api/v1/docs/config) | a frozen copy; a sweep's combinations all name the base set, and what each changed is on its row of the [sweep](/api/v1/docs/sweeps) |
| the configuration it ran with | `rendered_config_id` on this header — a session's rendered profile, a backtest's rendered scenario set with one section per scenario; every sweep combination names its own | a frozen copy; no route serves its content yet |
| which configuration layer set each value of the configuration it ran with | `rendered_config_layers_id` on this header — a document with the rendered configuration's shape and a layer at each value, naming the `rendered_config_id` it describes | a frozen copy; no route serves its content yet |
| the broker configuration | `broker_config_id` beside `config_hash` on [broker](/api/v1/docs/broker) | a frozen copy, for a session and a backtest alike |
| the rules its results are grouped under | `composite_definition_id` on this header, beside `composite_definition_fingerprint` and `composite_key_version` | a frozen copy; no route serves its content yet |
| the backtest an AutoTrader session was held against | `twin_pairing` on this header: which scenario set its profile names, and what the start found | the set's file and its rendered document, frozen copies; no route serves their content yet |
| the input data | `data_windows` on this header; for a backtest the data's kind per scenario on [scenario details](/api/v1/docs/scenario-details), and for a sweep's combination also the file counts on its [sweep](/api/v1/docs/sweeps) row | a description, never the files themselves |

Two runs naming the same id share one frozen copy; an id cannot be passed back to a route as a
parameter. What no run keeps is the content of the tick and bar files it read — a later re-import
can change what a new run reads over the same window — and a live session keeps no copy of the
ticks it received from the venue: only the collector's recording of that window exists, and that
is what a backtest of it reads.

## Labels

Every key below carries the label to show it under. Use it as written — translate it if you
translate, but do not coin another: the label is how a reader finds the term in these documents,
and a word invented beside it already means something else somewhere.

[Fields](/api/v1/docs/fields) serves the labels as data, with a sentence for a tooltip and the words
for each value, for every key of this header. The tables here give the same labels.

## What the header holds

| key | label | what it says | values | null or empty | on the run list |
|---|---|---|---|---|---|
| `run_id` | Run | the run's identity: a timestamp and a hash | | never | `run_id` |
| `start_time` | Started | when the run started, in UTC | | never | `start_time` |
| `run_type` | Pipeline | which pipeline ran it | `simulation` — a backtest · `autotrader` — an AutoTrader session | never | `group` |
| `run_name` | Run name | the scenario set's name for a backtest, the profile's name for a session | | never | `name` |
| `parent_id` | Parent id | the run this one belongs to | | it stands alone | `parent_id` |
| `parent_kind` | Parent | what kind of parent `parent_id` names | `deployment` · `sweep` | it stands alone — or, with `parent_id` set, the run predates the field and its kind is unknown | `parent_kind` |
| `configuration_name` | Configuration | which file the run started from, by its path in the project — the name the [directory](/api/v1/docs/directory) lists it under; the file name alone for a file outside the project | | null on a run recorded before the field existed. The run list may still name the file, found through `config_id` | `configuration_name` |
| `config_snapshot` | Configuration file | the NAME of the file the run started from — never a path, and two files may share it | | never | `config_snapshot` |
| `config_id` | Configuration id | the content identity of the configuration the run was given: two runs naming one id were given the same configuration. For a stress variant run, the variant and its base together, so a changed base moves it | | empty: the run predates registered configurations, or its registration failed | `config_id` |
| `rendered_config_id` | Rendered configuration id | what the run ran with, every default filled in — a session's rendered profile, a backtest's rendered scenario set | | empty on a run recorded before the field existed — for a backtest, before backtests rendered theirs — and on one whose configuration could not be rendered or frozen | — |
| `rendered_config_layers_id` | Rendered configuration layers id | which configuration layer set each value of the rendered configuration — such as a model's default, a shipped file, the operator's own copy of it, a scenario, a profile, or what the start worked out itself. A document with the rendered configuration's shape and a layer at each value, naming the `rendered_config_id` it describes | | null on a run recorded before the field existed, and where the rendered configuration or its layers could not be built or frozen; the run's log then says why | — |
| `composite_definition_id` | Composite definition id | the content identity of the composite definition the run started under — the rules for which settings two accounts must share before their results add up to one | | null on a run recorded before the field existed, and where the definition could not be loaded or frozen | — |
| `composite_definition_fingerprint` | Composite rules | the fingerprint of the one section of that definition that applies to this kind of run — a backtest's or a session's; two runs whose fingerprints agree group their results by the same rules. Not `composite_definition_id`, which covers the whole definition and moves when any section of it changes | | null on a run recorded before the field existed, and where the definition could not be loaded | — |
| `composite_key_version` | Composite key version | which version of the projection from a run's settings to its composite key the run's keys are made with; keys of two versions are never compared | | null on a run recorded before the field existed, and where the definition could not be loaded | — |
| `app_version` | App version | the version of the application that ran it | | never | `app_version` |
| `git_commit` | Commit | the commit the run's code came from | | unknown | `git_commit` |
| `reporting` | Reporting | whether the run was commissioned to write reports | `expected` · `none` | never | `reporting` |
| `origin` | Origin | who started the run — the block below | | the run predates the block | the four `origin_` fields |
| `twin_pairing` | Twin pairing | the backtest an AutoTrader session's profile names, and what its start found — the block below | | a backtest; a session recorded before the field existed | — |
| `code_identity` | Code | which code ran — the block below | | the run predates the block, was not commissioned to report, or its code could not be read | — |
| `ticks_from` | Ticks from | where the run's ticks came from | `archive` · `venue` | the run predates the field | `ticks_from` |
| `orders_to` | Orders to | where the run's orders went | `simulated` · `venue` | the run predates the field, or a session whose dry-run setting was refused — it never traded | `orders_to` |
| `data_windows` | Data windows | the market window each unit was declared to cover | | the run predates the field | `data_windows` |
| `run_purpose` | Purpose | what the run is for | `regular` · `fixture` · `certificate` | the run predates the field | `run_purpose` |
| `features_beyond_venue` | Beyond the venue | the order features a backtest was allowed beyond what its venue's API holds, as its scenario set declared; empty for every other run | `stop_loss` · `take_profit` | the run predates the field | — |
| `report_contract` | Report contract | the API contract the run's reports were written under | | the run predates the field | `report_contract` |

## Origin — who started the run

In these documents the word *origin* on its own means only this: who started a run, for whom, and
where. Everything else has a qualified name: a `data_origin_class` says whose recording a run's data
is, a `disturbance_origin` whether an outage was real or injected. One served field still carries the
bare word for something else and is being renamed: the configuration directory row's `origin` (where
a file lives).

| key | label | what it says | values | on the run list |
|---|---|---|---|---|
| `origin.channel` | Started via | how the run was started | `cli` — the command line · `sweep` — an optimization sweep · `direct` — a direct call · `api` — through the API | `origin_channel` |
| `origin.client` | Client | who made the call | `console` at a terminal, otherwise the API consumer's name | `origin_client` |
| `origin.principal` | Started for | on whose behalf the run was started — the console's own principal, or the account a token acts for, which may be a person or a service | `operator` at the console, otherwise an account id | `origin_principal` |
| `origin.host` | Host | the installation the run ran on: its minted identity, `h_` and six characters | | `origin_host` |
| `origin.allow_dirty` | Uncommitted code allowed | whether real orders were explicitly allowed from code that was not committed | `true` · `false` | — |
| `origin.first_start` | Declared first start | whether a session trading real money was declared the bot's first start — the one way it starts without a carry-over to continue; `false` on a run recorded before contract 37 | `true` · `false` | — |
| `origin.accept_composite_change` | Changed configuration accepted | the composite the start was told it may continue what the venue still held under — the key the start was given, recorded as typed; the session's `composite_change_accepted` warning says whether it let anything through; null when the start was given none, and on a run recorded before contract 41 | a key, e.g. `7f3a9c2e` · null | — |
| `origin.book_closed_externally` | Notes declared closed outside the bot | the position notes the start was told were closed outside the bot (`--book-closed-externally`), recorded as typed; the session's `book_closed_externally` warning and its trades with `close_reason: closed_externally` say which it booked — only what the venue's balances confirmed; empty when the start was given none, and on a run recorded before contract 63 | a list of position ids, e.g. `["pos_btcusd_7"]` · `[]` | — |

## Twin pairing — the backtest a session was held against

An AutoTrader profile can name the backtest that tested its strategy. Every start loads that
scenario set, renders its scenarios and compares the strategy part of their composite key with its
own; the result is written here once, as it stood when the session started, so it stays true when
the set changes later. It informs and never refuses a start.

| key | label | what it says | values | null or empty |
|---|---|---|---|---|
| `state` | Pairing | what the start found | `same` — the set runs this session's strategy · `different` — it runs another · `not_checked` — a backtest is named and could not be compared · `not_declared` — the profile names none | never |
| `tested_by` | Tested by | the named set's file name — never a path | | null: the profile names no backtest |
| `set_config_id` | Set configuration id | the content identity of the named set's file as it stood at the start — the id a backtest of it records, so this is the key to join the backtests on. Computed from the file's content, so it is there even where the session's machine could not keep a copy | | null: the set was not read, or the profile names none |
| `set_rendered_config_id` | Set rendered configuration id | the named set's rendered document, frozen at the start — what the session was held against. Rendered with the session machine's application settings, so it is no key to join on | | null where `set_config_id` is, and where it could not be rendered or frozen; the session's log then says why |
| `set_composite_strategy` · `session_composite_strategy` | Set strategy · Session strategy | the strategy part of each side's composite key | | the set's: null unless the comparison was made; the session's: null where the profile names no backtest, and where its own strategy part could not be made |
| `reason` | Reason | why the comparison could not be made, as a sentence — never an error's text or a path, which only the session's log carries: the file is missing or unreadable, it names a sweep, the set allows order features beyond its venue, runs more than one strategy, runs only on another market model or under stress, the session itself runs under a stress test, or the comparison itself failed | | null: the comparison was made, or the profile names no backtest |
| `left_out` | Left out | the set's scenarios that can be no twin, each with why — one under a stress test, one of another market model | | empty: none left out; null: the set was not read, or the profile names none |
| `strategy_changes` | Strategy changes | for `different`: one entry per differing setting, as below | | empty otherwise |

Each entry of `strategy_changes`:

| key | label | what it says | values | null or empty |
|---|---|---|---|---|
| `strategy_changes[].setting` | Setting | which strategy setting differs, by its path in the configuration | | never |
| `strategy_changes[].set_value` | Set value | what it holds in the scenario set the profile names | any JSON value | null: the set does not hold the setting, or holds it without a value |
| `strategy_changes[].session_value` | Session value | what it holds in the session | any JSON value | null: the session does not hold the setting, or holds it without a value |

A pairing that is not `same`, and a missing one on a profile whose `run_purpose` is `regular` — a
dry run included — is also a finding in the run's validation result: `twin_pairing_different`, `twin_pairing_not_checked`,
`twin_pairing_not_declared`, each described by `GET /api/v1/validation-checks`.

## Code — which code ran

`code_identity` names this repository (`framework`), every other repository a component came from
(`repositories`), and one entry per decision logic and worker (`components`). Their labels are
Framework repository, Repositories and Components.

**Every path in it is relative to a repository the run recorded.** A repository's `root` — and its
`patch_ref` — is `.` for this repository, its path inside this one for one within it (`user_algos`,
`user_algos/vendor/lib`), and its directory's name for one outside. Where that name is taken, by
another one outside or by one inside, it is served with as much of the end of its path as tells them
apart — `a/algos` and `b/algos` — and marked ` (outside)` where even its whole path reads like one
inside. Such a name is unique within one header and is no key across runs: the same repository can
lie elsewhere on another machine. A component's `source_path` is relative to its own repository; its
`name` and `type` — a decision is named by its type, which may be a path — are relative to this
repository first. A path that lies in no recorded repository is shown by its file name only. No
absolute path of the machine the run ran on is served.

| key | label | what it says |
|---|---|---|
| `root` | Repository folder | which repository, as above |
| `in_repository` | Versioned | whether that directory is under version control at all: false also for a directory the repository around it ignores; null when version control gave no answer, or the code could not be read |
| `commit` · `branch` | Repository commit · Branch | as checked out when the run started; null when unknown |
| `commit_subject` · `recent_commits` | Commit message · Recent commits | the commit's message line, and the last commits on its first-parent line, newest first, each the first 12 characters of its hash. Null on every run but a session of a deployment, and where they could not be read; a shallow clone lists only the commits it holds. A commit message is free text, so it can say what a strategy does, and whoever may read this run's header reads it |
| `dirty` | Uncommitted changes | whether the working tree differed from its commit |
| `uncommitted_count` · `changes` | Uncommitted count · Changes | how many changes there were, and the first of them |
| `diff_hash` | Change hash | a hash over the content of every changed path; null when nothing was changed, and when the state is unknown |
| `patch_ref` | Patch | where the patch restoring those changes was kept, relative as above; null when none was |
| `patch_excluded` | Not in the patch | changed paths deliberately left out, such as credential files |
| `restorable` | Restorable | whether the repository's code can be put back exactly |
| `components[].role` | Role | `decision` · `worker` |
| `components[].name` · `type` · `version` | Name · Type · Version | the instance's name — a decision's is its type — the type the configuration named, the version the component declares |
| `components[].source_path` · `repository` | Source · Repository | the file it was loaded from, null when the component could not be found; the repository it belongs to, null when it lies in none, and when it could not be found or read |
| `components[].package_digest` | Package digest | a hash over the files of a user's own component; null for one that comes with the application, and when its files could not be read |

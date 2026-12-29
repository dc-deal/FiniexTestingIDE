# Reporting Pipeline Tests

`tests/framework/reporting/` — unit coverage for the unified reporting pipeline (#391–#403): the
builders that DERIVE the canonical model, the IO/store layer that PERSISTS it, and the console
renderers that PRESENT it.

## What this suite is for

The pipeline's whole point is that one model feeds every surface — console, file, CSV, API JSON —
so a number is derived **once** and rendered many times. That only holds if the derivation is tested
independently of any surface, which is what these tests do: they build a model from real result
objects and assert on the model, then render it and assert on the text.

Two rules the suite exists to defend:

- **No decisions in reports.** A builder calculates and a renderer prints; a verdict ("is this worth
  a warning?") belongs to a validator. Tests that pin a threshold here are pinning *presentation*
  (colour, order), never *whether* something fires.
- **Stamp at the source.** Any value a report needs is resolved once from its owner and carried on
  the record. A renderer that re-resolves — instantiating a config manager, re-reading a broker
  spec — drifts per surface, so the tests construct records and never let a renderer reach outward.

## Layout

| Group | Files | What they pin |
|---|---|---|
| **Trade & order** | `test_trade_history_report` · `test_trade_history_render` · `test_order_history_report` · `test_fill_slippage` · `test_trade_excursion` · `test_trade_projection` | the trade record end to end: MAE/MFE in the instrument's own unit, R/expectancy, per-execution rows; a shared fill counted per UNIT, so two scenarios minting the same synthetic id do not share it, and the count holds on a filtered list; a streak is the longest of ONE account, never an interleaving of several; an order-history row says absent as null and serves its closed vocabularies as enums, names the type each order was asked as and a close row's close type; a trade row states the position's size at entry and how many records the position produced, counted before any filter; the failed-order line counts every failure, and says how many the capped history still lists; an executed order-history row says where its commission came from (`fee_source`, #508), null where nothing executed, with its CSV column beside the commission; the slippage block prints the execution statistics' totals as served — one line per reference kind, a kind whose reference was never captured said so, nothing where no fill was recorded — and computes nothing (#631); every fill measured against the price its order names (#631) — a market order against the mid when it was sent and every part of a split fill against the same one, a limit against the limit in force after a modify, a stop and a stop-limit against the trigger in force in the shape both pipelines write it, an adopted order like one the session sent, a stop-loss or take-profit close against the level that fired — every part of one, also a close the venue ended after a part and sent again, by the level the executor keeps per fill; a fill without its reference counted as not measured; an order-history row finds its own fill through the event it was booked with and carries the figures flat into its CSV; a trade's protective exit measured against its level, 0 where the simulation fills it; a close outside the bot (#627) counted as `external_closes`, never as a manual close, its row carrying `exit_observed` false |
| **Portfolio & execution** | `test_portfolio_report` · `test_portfolio_render` · `test_aggregated_portfolio_report` · `test_execution_stats_report` · `test_execution_header_summary` · `test_pending_orders_report` | balances and currency aggregation; execution counters, `orders_failed` held to the declared category of failed endings and summed into the totals; the pending-order counters derived from the order events — each submission counted once by its first in-flight ending, adopted orders and denials not at all, durations from answers only, and the four adding up to the submissions; the header a reader sees first; the figures derived in the builder rather than the renderer (`max_dd_pct`, the spot estimate over the stamped currency split, `execution_rate_pct`); several scenarios are several ACCOUNTS — their closing equities add up only as `total_final_equity`, `final_equity` is undefined over them, the peak beside the drawdown is that account's and the highest peak is named apart, and the recovery factor is undefined over several; with no account declined the trio names the first account and its peak, and a spot row takes its currency split and value estimate from the unit, never from the symbol string; a unit's fills split by fee source (#508) — folded from its order events in both pipelines, one entry per source that occurs in declaration order, a fill charged nothing still counted, nothing for a unit that executed nothing, summed per currency, keyed by the source's name in the JSON and read back as empty from an artifact older than the field; the fills' slippage per unit and reference kind, and the run's figure re-derived over every fill, never a mean of the units' means, with a fill whose reference was not captured counted and not measured (#631); the console's `Fee source:` line under the costs of an AutoTrader session — the venue's, the estimate's or both, `1 fill` singular — and none for a backtest, for a session charged nothing per fill or for one that executed nothing; every figure that can go below zero keeps its minus in front of the currency symbol (`-$0.49`, `-€44,56`) — the spot estimate, usable funds, a margin balance, the executive summary's unrealized mark, swap and spread — while the magnitude formatter the P&L formatter builds on still drops it, and a swap credit or a price improvement is a gain in the cost lines instead of a zero, all in both account models; a unit's five deepest drawdown periods (#529) served ranked and keyed by `rank`, none for a unit that never fell, and printed one line each under the drawdown line — rank, share, amount, peak, span and recovery, a dash for an instant nobody recorded, both account models |
| **Configuration at the start** | `test_config_layer_display` | the display a run logs at its start (#674): one line per value a file layer sets over another — what it overrides with the value below, or that it repeats it; nothing over a model's default or for a value written outside a merge; null and a long value written as a file writes them; every value a shipped profile sets over a file has its line; a backtest shows what every scenario shares once, a profile-built run shows what its base sets; a run logs it, a sweep combination does not and a sweep logs its base once; loading a set alone shows nothing |
| **Run-level** | `test_run_summary` · `test_run_summary_render` · `test_run_meta_report` · `test_run_console_renderer` · `test_shared_report_coordinator` | the cross-section KPI model and the one coordinator both pipelines share; an undefined `profit_factor` survives the JSON round trip as `None`; the unit roster reaches the summary and holds `declared = disabled + absent + counted` — an AutoTrader session that aborted at startup is declared and ABSENT, one that ran is counted; the disabled count comes from the LOADER, never from a batch that cannot contain a disabled scenario; the run's market time — its units' tick timespans covered together (one window shared by two scenarios counts once) beside their sum, measured to the last tick PROCESSED; the slippage block printed once — after a single unit's table, so an AutoTrader session has it too, and only inside the aggregate of several units |
| **Venue account** | `test_venue_account_report` · `test_autotrader_session_summary` | the venue's account per live session from its broker-truth lines (#362): the first start and the last end read counted, an empty account a count of nothing and a part the read gave up on null and named, positions counted on margin only; the reconcile lines, the divergent ones, where the last one left the books and the latest divergence by name; no row for a unit that asked nothing; the reconciliation's totals over the session (#631) — served as the reconciler kept them, counts null when it was switched off and 0 when it never came due, and a row for a session that reconciled without a line. The session summary prints the block from the model — unread as unread, a missing read as not recorded, the totals as a `Cycles:` line in yellow where no cycle reached the venue — beside its stats, and prints nothing for a session that asked no venue. Its stats line names how an `emergency` came about where it was no crash: an operator stop, or a refusal at the first tick (#588) |
| **Signal** | `test_signal_report` | see below |
| **Feed stability** | `test_feed_stability_report` | disturbance episodes across both staleness domains (#451) — every boundary derived from observed state, a stress config contributing only its label |
| **Diagnostics** | `test_profiling_report` · `test_worker_decision_report` · `test_block_splitting_report` · `test_scenario_details_report` · `test_broker_report` | per-worker timing, decision breakdown, window splitting, broker facts — among them where the venue reports a fill's fee and whether the run's fills carry the venue's own figure: false in a backtest, the executor's answer in a session (#631); the #420 cadence figures derived once in the builder, and null where they are not defined; a unit that did not track its decisions names its logic and serves its counters as null, never zero; the console names a scenario's passes beside its ticks on every record that counts them, equal ones too (#460); the time of one algo pass beside the time per tick, the budget recommendation and the P5 count taken per pass, an older record keeping its per-tick figures and a unit whose algo never computed taking no part (#460) |
| **Deployment** | `test_deployment_history` · `test_profile_fingerprint` | see below |
| **Store & warnings** | `test_report_store` · `test_warnings_errors_report` · `test_run_list_figures` | the cross-run ledger; that a CSV cell holds the value the JSON and the API serve — `partial`, never `CloseType.PARTIAL`; that a `run_group` does not hide a run from the index or from any report route; the tiered warning model (#395); that an operator Ctrl+C is told apart from a crash, both of which arrive as `shutdown_mode='emergency'`; that a finding's origin (`check` / `domain`) reaches `WarningRow`, that an advisory sharing a result with a rejection is kept, and that a Tier-2 log-pot row claims no origin; that the outcome counts each channel the same way in both pipelines although their warning rows differ; that the run list keeps its three states apart — no ledger record (null), closed without figures ([]), figures per currency — and reads the ledger again only after it changed; that a row counts its units (#666) — 2 of 3 over two currency rows, 0 of 2 on a run whose units all failed, null where nothing recorded them (the route serves the same, `test_api_endpoints.py`) |
| **Run origin & code identity** | `test_git_repo_identity` · `test_code_identity` · `test_run_origin` · `test_certificate_tree_state` | see below |
| **Release gates** | `test_release_certificate_check` · `test_release_gate_intent` | see below |
| **Run streams** | `test_run_stream_reader` | the two ends of a run stream, read without its middle (#611): the header, the first record and the last complete one; a stream with its header only, an empty file, a file without a header; a line cut off mid-write left out and reported, a record whose newline was not written kept; a last line longer than one step back from the end; a long stream read at its two ends only (the bytes read are counted); a complete line that does not parse, a line that is not an object and a byte that is not UTF-8 named as a damaged file |
| **Run streams** | `test_run_stream_appender` | the appender a run stream is written through (#579): a header line naming the stream, its version and its run; every record readable while the stream is open, a None value left out; the first failure — at a write or at the open — said once on the session's channel, after which nothing more is written; a killed writer leaves every record it wrote before the kill |
| **Run streams** | `test_run_stream_kept_lines` | a money-record stream keeps what it could not write (#632): the failed line and every later one wait in memory in their order, the first failure of a stretch said and told once; a line half on the disk is cut before the kept lines are written again; a failed force writes again every line since the last good one; the cadence forces new lines and only new ones; the close makes one last attempt and says what is lost; a stream that could not be opened starts its file afresh; the writer counts only complete lines and never lengthens a file it cuts |
| **Run stream's own file** | `test_run_stream_hot_file` | a stream's file as a page reads it (#579): on a file written in the order of its time, a page found by bisection equals the page read whole, over every window and limit, with frames sharing an instant or a millisecond, a last line cut off or lacking its newline, and a file without a header or a record; a further header line is no record; such a page parses only the lines it probes and serves; a record without its time is refused where it is read; a damaged line names its number |
| **Run streams** | `test_run_stream_day_records` | a session's streams sealed per trading day (#476): the day moves into its day record with every line as written and the file starts afresh, naming the next day; the footer says what the day holds; a day with no record is sealed too; a stream opened after a seal names the running day, one opened before names none, and a backtest's never; a stream that stopped writing is not sealed; a day that cannot be sealed is said once and goes with the next, and so does a day whose file cannot be started afresh — its record removed again, the stream still written; a record that cannot even be removed loses no line; a session killed between the day record and the fresh file, and a read a seal overtakes, read each line once (the rule that leaves a sealed file out is shown to matter: switched off, these go red); a writer on another thread never writes into a seal; the union equals the stream unsealed over several seal positions; a time window, and a day outside it not opened; the two ends right after a seal and across days; the overview from the footers, reading no record but the stream's two ends, each footer read once, the running file read once — a seal between two reads of it would count a day twice, shown both by a seal at the listing and one between the file's read and the reading of its ends; a last line cut off before the seal left out, with the footer, the read, the ends and the order-event report each still saying so; a stream opened after the last seal is not due a day record; a record's time is the first of its time fields that reads; the tick stream record and each diagnostics sink sealed into a run directory held to the declaration; a page (#580): walking the stream page by page from where the last one ended meets every record once for every limit from 1 to 10, with its number in the whole stream, a record keeps its number when its day is sealed, a page never ends inside a millisecond and serves a millisecond fuller than the page whole, the read stops at the day that fills the page and counts the days after it from their footers, a window ending inside a day counts that day by its times, the newest record's time, a session killed between the day record and the fresh file numbers each line once, and a record without its time makes the page unreadable — in the running file, in a day read, and in a day only counted; what a read costs (#580): the overview, the two ends, a page and a time window each ask a sealed day for its status at most twice — to find it and to read its footer — and the stream's file once, and a day record taken back after the listing is read from the file the read began with |
| **Aggregation** | `test_fold_rows` | the one fold the report sections' aggregates go through (#557): every fold table in the catalog resolves, every table defined under `aggregation/tables/` is listed in the catalog, no row folds through every table without raising, every source names a field of its row model, a weight is a count that adds up and only a derived figure has a derivation; a table's served model holds its figures plus the fields it declares outside the fold, both ways, and a figure the fold can answer empty — read from a field or a function that can be None or is typed `Any`, never from the table's grain — is served as optional; a model only part tables fold names the fields none of them folds, both ways; a figure read through a named function, its declared empty value answered when no row carries one and read as served by a derivation, a companion taken from the row that won its leader and filled only when none won; the two kinds of addition each keeping its own last bit (`0.6` against `0.6000000000000001`); groups in sorted or first-seen order; a compensated weighted mean as the quotient of two sums; and a table refused when it is resolved — a companion of a computed figure, a rate without a derivation, a reading of one account without an account field, a derivation for an undeclared figure |
| **Consoles** | `test_consoles_compute_nothing` · `test_report_model_derived_fields` | the end-of-run consoles compute nothing (#557): every console module the two report coordinators reach, found through their imports, is refused an aggregate call — a `sum`, a `max` over values, a mean — while a `max` over string lengths, which sizes a column, passes, and the lock itself refuses what it should; and every figure a console used to compute from fields of one model is a computed field on that model, served with it: the scenario details' non-flat signals and their shares, per algo and heartbeat pass and per tick in a record written before contract 57 (#460), the report's failed and completed counts, the feed's fresh share, the booking periods' counts and their difference from the run's figure, the counts of the cold start, the safety days, the errors, the signal usages and the broker scenarios, the walk-forward class the robustness report serves and the validator fires on, the performance-tracking class, and the deployment caption folded through its table; a record written before contract 52 answers what its own fields give and serves null for what it does not keep; a trade whose exit lies before its entry — a position restored at boot — has no tick duration |
| **Persistence contract** | `test_report_io_encoding` | artifacts are UTF-8 on disk and read back as bytes, so neither writer nor reader lets its locale pick the codec — plus a drift guard that no IO unit reintroduces the platform default |

## `test_run_identity.py` — the id, the header, the derived index (#475)

A run used to be identified by a second-resolution timestamp directory name. Measured: 188 runs,
4 collisions, two across run types — and the resolver returned the FIRST match, so the API served
one run's artifacts under another run's id. A frontend could not detect that, because nothing in a
report payload said which run it belonged to. Both halves are closed now: the id is distinct, and
**every artifact carries the `run_id` it was built from**, so a consumer can check what it
received instead of trusting the route it asked on.

| Class | What it pins |
|---|---|
| `TestTheIdIsDistinctAndStillReadable` | two runs in the same second get different ids; the timestamp prefix keeps byte order equal to time order (the index sorts on it, the sweep ranking tie-breaks on it); a taken id is re-minted rather than joined; **the id stays inside `[0-9a-f_]`** — a consumer interpolates it into a URL path unencoded, and that safety is now asserted rather than merely true |
| `TestTheHeaderSurvivesTheRunItDescribes` | the header round-trips, and it stands alone — written at the run's START, so a run that crashes before producing anything is still identifiable |
| `TestTheParentIdSaysWhatKindOfParentItIs` | `parent_id` holds two different things of one shape — a sweep id and a deployment id — so the header carries `parent_kind` beside it. Pins the kind through a register and a rebuild, that a standalone run names neither, and that a header written before the field still reads: it keeps its parent and reports an unknown kind, because refusing the pair would make the index unreadable for its own history |
| `TestTheIndexIsDerivedAndRebuildable` | delete the index, rebuild from the headers, get the identical result. That is the property the design rests on — an index that could not be rebuilt would be a second source of truth. Also: a run is addressable without walking the tree (the sweep combination sits one level deeper and the lookup no longer has to know — it is a `simulation` with a `parent_id`, not a type of its own), an unknown or crafted id resolves to nothing (index membership replaced a shape check — it is the stronger guard, since it accepts only ids that exist), and the run's **artifact list** is told, never inferred — the list rather than a boolean, because the two pipelines produce different sets (measured: an AutoTrader session writes fewer files than a sim run), so a consumer that only learned "yes, some" would still be guessing which. A header that cannot be read is left out of a rebuild, and the rest of the runs are indexed |
| `TestTheIndexListsOnlyWhatTheStoreDeclares` | #621: `artifacts` and `stream_files` are allow-lists drawn from the run store's declaration. Every declared file in `io/` lands in its own column and the records a session writes as it runs in neither; a file nobody declared — the temporary file of an interrupted atomic write among them — is listed nowhere, and such a file alone is not a report |
| `TestTheRunSaysWhatItIsFor` | #576: `run_purpose` and `report_contract` survive the index and its rebuild; a header older than the field takes its configuration's CURRENT declaration in the index — never written back into the header — found by its file name where the file moved and every file of that name agrees (#674), and reads as unknown when that configuration is gone, or it or another file of that name cannot be read; a header's own purpose is never replaced by a declaration |
| `TestTheRunSaysWhichFileItStartedFrom` | #674: `configuration_name` survives the index and its rebuild; a header older than the field is named by the run-config store, only where the content id AND the file name agree; a recorded name is never replaced |


## `test_run_purpose_stamp.py` — what a run is FOR, on its header from the start (#576)

Both pipelines stamp the purpose their configuration declares, and the contract their reports are
written under, into the header they write at the start — a backtest through `ScenarioSet`, a session
through `create_autotrader_loggers`. A configuration that declares nothing is stamped `regular`.
The second class pins the guard every other test runs under: a run a test starts from a
configuration that is not a fixture fails that test, and a certificate header is refused at the
index (`tests/conftest.py`, *Every run a test starts is a fixture* in the runner documentation).

## `test_git_repo_identity.py` — the git reads behind a code identity (#551)

`git_info_utils` answers what a code identity asks per repository — which commit, is the working tree
different from it, what patch puts the difference back and, for a session of a deployment, which
commits led there — and none of the answers may depend on how the developer configured git.
Measured in review before these tests existed: `status.showUntrackedFiles=no`
hid an untracked strategy, an assume-unchanged file was invisible to `git status`, and
`diff.noprefix=true` made a stored patch unappliable. Each case builds the repository that produced
one of those answers in `tmp_path`, never this working tree; only the two framework-root cases read
`/app`, and only with `rev-parse`. The repositories come from `tests/shared/git_test_repos.py`, whose
OWN git calls ignore the global and system configuration — the code under test is left exposed to it,
because that it answers the same anyway is the subject.

| Class | What it pins |
|---|---|
| `TestARepositoryIsReadByItsOwnRoot` | a repository is addressed by its root, not the cwd: a clean one names its commit and no changes, a modified tracked file and an untracked file each make it dirty, a new directory is listed file by file, an ignored file does not count, and a path in no repository has no top level |
| `TestTheFrameworkRootIsTheCodesOwn` | with the cwd in another repository, the framework root and the commit are still the checkout the CODE is imported from |
| `TestNoGitIsUnknownNeverAnError` | without a git binary every read answers None and none raises |
| `TestAUserConfigurationCannotHideAChange` | `status.showUntrackedFiles=no` hides nothing; a file flagged assume-unchanged or skip-worktree counts as changed (`!h <path>`) and its edit is in the patch — forced deterministic with `utime` and `core.trustctime=false`, because `update-index` clears only the first of the two flags and a stale stat entry otherwise hides a same-size edit; a submodule edited under `diff.ignoreSubmodules=all` still counts |
| `TestThePatchRendersTheSameUnderAnyConfiguration` | under `diff.noprefix`, `diff.mnemonicPrefix`, `diff.context=0`, colour and an external diff driver, **the patch applied with `git apply --binary` onto a fresh clone reproduces the tree byte for byte**, and its bytes equal the ones rendered without those settings |
| `TestTheRepositorysOwnIndexIsNeverTouched` | the patch is rendered over a temporary index copy: the real index is byte-identical afterwards, flags and `??` entries included |
| `TestTheTemporaryIndexKeepsGitsRacyCheck` | the copy keeps the index's mtime, so an entry git can only judge by content (same size, same second) still reaches the patch — built deterministically with a held `index.lock` |
| `TestAPatchWithoutAnOrdinaryHead` | an unborn HEAD with staged and untracked files yields a patch against the empty tree; a SHA-256 repository restores from its patch, and an unborn one diffs against ITS OWN empty tree (skipped where git cannot create one) |
| `TestIgnoredFilesAreListed` | every file of an ignored directory is listed; a directory nothing ignores lists nothing |
| `TestTheCommitHistoryOfARepository` (#559) | the commits are listed newest first as prefixes of one length, a merged branch stays off the first-parent line and the list stops at its limit; a fresh clone of depth N+1 reaches the older commit and one of depth 1 does not; a clone that re-fetched itself shallowly lists what it holds, beside a `rev-list --count` that answers a wrong number with exit 0; a repository without a commit answers unknown; one read failing leaves the other standing; a subject that is no UTF-8 is still a subject; neither a configured output encoding nor a signature setting changes what a read answers |
| `TestAHeadBeingRewrittenIsReadAgain` | a read about HEAD that git answered as missing is read once more: the commit list and the subject both arrive when the first read failed the way a ref being rewritten on the bridged drive makes it fail ("unknown revision", "does not have any commits yet"); a failure about something else — a path in no repository — runs once and answers unknown. The race itself cannot be timed in a test, so git's first answer is replaced and the second goes to real git |
| `TestTwoAbbreviationsOfOneCommitAgree` (#559) | a shared prefix is one commit, another commit does not agree, and an unknown commit agrees with nothing, not even with another unknown one |
| `TestTheReadsAreRunAtMostOncePerProcess` | a second read answers the first state; `clear_git_caches()` reaches every cache — each read goes back to git after one clear |

## `test_code_identity.py` — which code ran, read from real temporary repositories (#551)

A run header used to name this repository's commit and nothing else, while a user strategy lives in
a repository of its own. These tests pin the builder that closes that gap, against repositories
created in `tmp_path` — never against this working tree, whose state would decide the result. An
autouse fixture stands a temporary repository in for the builder's FRAMEWORK root
(`get_framework_root`) for the same reason, and because `git status` on this tree costs ~1.8 s.
Every read is cached per process — git's and the package digests — so each test clears
`clear_git_caches()` AND `clear_package_digest_cache()` before and after; clearing one leaves the
other holding the previous case.

| Class | What it pins |
|---|---|
| `TestTheFrameworkRepositoryIsAlwaysStated` | a dirty framework records its changes, a content diff hash and the patch reference its sink returned — the patch stored under the SHA256 of its own bytes, restorable onto a fresh clone; a clean one is restorable from its commit alone and keeps no patch; without git the state is UNKNOWN, still names the checkout and never counts as clean; a checkout git refuses to read is unknown, never "unversioned" |
| `TestTheDiffIdentifiesAndRestoresTheTree` | the diff hash is stable across captures and moves with the content; the stored patch, read back from the real store by the recorded reference, restores the tree; a clean repository records no diff; **the diff hash is the same with and without hostile diff settings, and for the same delta in a SHA-1 and a SHA-256 repository** — whose patch bytes differ |
| `TestAComponentNoCommitCanContainIsUnversioned` | a strategy in a directory the framework repository ignores, and a strategy file its own repository ignores, are both unversioned: no repository, a digest that is not the digest of nothing and moves with an edit, and a dirty identity although `git status` sees a clean tree |
| `TestCredentialHomesNeverReachThePatch` | a modified placeholder and an untracked key under a `credentials/` directory are listed in `patch_excluded`, absent from the patch bytes, and restored as committed / absent while the rest of the tree comes back; the diff hash records THAT they changed and does not move with their content |
| `TestWhatAPatchCannotCarry` | an untracked nested repository and a submodule with edits inside are recorded but never restorable — the patch cannot hold their content |
| `TestTheComponentIsIdentifiedByItsPackage` | a strategy loaded from a path names its file, its repository and its declared version; the package digest is **equal for the same code committed or not**, moves when a SIBLING module changes while the version string does not, and ignores a bytecode cache; a file at a repository's root is its own package — a sibling file does not move it; a component in no repository is identified by digest but never clean; one named by several scenarios is recorded once |
| `TestEveryComponentOfARunIsRecorded` | a CORE decision, a CORE worker and a path worker each carry their declared version, their file and their repository; the framework is not listed a second time among the other repositories |
| `TestAComponentThatCannotLoadIsRecordedWithoutASource` | a decision or worker module raising `NameError` at import, and a `get_metadata()` that raises, degrade to an entry without a source plus a warning naming it — the components beside it are still recorded; a missing file likewise |
| `TestTheCommitHistoryIsReadOnlyOnRequest` (#559) | nothing is read unless asked; a request fills every repository; an uncommitted tree keeps the history of its commit |
| `TestAnUnreadableHistoryStaysUnknown` (#559) | a history that does not answer stays null and moves nothing else in the state; a repository git could not read and a package nobody can vouch for get no history; a list that does not start at the recorded commit is left out |
| `TestTheCaptureDescribesTheTreeItStartedFrom` | a second capture in one process repeats the first after an edit (cached); `verify_component_digests` is quiet while nothing moved and names the component whose package was edited, gained a file, or lies in no repository; a new process sees the edit |

## `test_certificate_tree_state.py` — a certificate is not dirtied by its own artifact (#466)

Runs `get_git_info` against a scripted `git`. The stand-in drops the `-C <root>` and pinned
`-c key=value` arguments before its lookup and FAILS on any call it does not know, so a new git call in
the reader shows up here first. Pins that an untracked artifact under the reports directory is exempt,
and that the exemption stays narrow: a modified tracked file there, an untracked file elsewhere, a
sibling directory sharing the prefix and an entry flagged assume-unchanged all still count.

`TestTheCertificateReadsTheRunsCodeIdentity` runs the certificate identity itself against throwaway
repositories, because it now reads the run's code identity (#551): its own artifact is neither a
change nor in the patch; a dirty tree is digested — with the same `diff_hash` it has without the
artifact — and its patch kept without the artifact in it; a modified committed file in the reports
directory still counts; and an unreadable tree is `git_dirty`, refused for a declared release as
`TREE STATE UNKNOWN` while a `dev` rehearsal stays exempt — the fail-open the old read had.


## `test_release_certificate_check.py` — all four certificates describe this release and this code (#640)

A family's own check judges its newest report alone. These hold the check that asks once before the
tag: `TestEachCertificateIsHeldToTheRelease` walks every way one certificate can fail to stand,
`TestTheCodeIsTheCodeItWasTakenOn` that only files in a reports directory may change since its commit,
`TestTheTreeItself` that the tree is clean. `TestTheIndexKnowsWhatLeft` holds the certificate index to
what is on disk, because a removed report left no newer file and was served as a path that no longer
existed. `TestChangedPathsSince` asks a throwaway repository; the others stand in for git, because the
rule is what is asserted and this repository's history would pass or fail by the day.

## `test_release_gate_intent.py` — a live adapter run that declared its intent (#640)

The live adapter suite stays out of the daily runner, so what it does with nothing to run is held
here: a missing key fails a run with `--place-real-orders` or a named release and skips a bare one,
and `--place-real-orders` with no real-order phase ends with a failing exit code.

## `test_run_origin.py` — where the two blocks are written and read (#551)

The capture is mostly replaced here: what is under test is the wiring from the entry points to the
header, and from the header to the index and the ledger. One class runs a REAL capture, because the
ledger's versions depend on the component resolution alone and nothing else would go red.

| Class | What it pins |
|---|---|
| `TestTheOriginIsAlwaysStated` | the console states `console` / `operator` / the host, which under isolation is the declared test id; an allowed dirty start is recorded; a broken host identity file refuses before anything is stated and is left byte-identical — and refuses a SIMULATION as a configuration error: the startup-abort exit code 1, the message naming the file, no stack trace |
| `TestTheHeaderCarriesBothBlocks` | both blocks round-trip; a header written before them reads as unknown; an unreadable framework state counts as dirty |
| `TestTheScenarioSetStatesBoth` | a set constructed without a channel says `direct`, a declared one says what it was told; a reporting run captures over EVERY scenario's strategy, a run commissioned not to report captures nothing and still states its origin |
| `TestTheEntryPointsDeclareTheirChannel` | the strategy runner CLI declares `cli`; the optimization runner declares `sweep` for every combination |
| `TestTheIndexProjectsBothBlocks` | the flat columns say what the header says, None where it says nothing; a rebuild reproduces the append exactly; an unreadable framework is unknown in `framework_dirty` and dirty in `code_dirty`; the run list serves the origin (contract 26) and never the dirty flags |
| `TestTheLedgerReadsItsProvenanceFromTheHeader` | an AutoTrader row takes its versions and `git_dirty` from the header — dirty when only the ALGO repository is, an unresolved worker left out; the header is read from the run directory the caller holds, **never through the derived run index** — a session no index row names still finds it; a clean run is clean everywhere; no recorded identity, an unreadable header and a missing run directory read as unknown and dirty, never clean, and each says so in the run's OWN log; the row's `git_commit` is the header's framework commit, and a branch read for another commit is left out; a simulation row reads the header in its own run directory, reports the versions of the snapshot's strategy, not the union, and reports an unknown identity in its summary log |
| `TestARealCaptureReachesTheLedger` | a real capture of a CORE decision, a CORE worker and a worker loaded from a path in a committed algo repository, written into a real live header and read back through the ledger: every component has a source, the decision and worker versions are the ones the classes declare (the path worker's distinct on purpose), `git_dirty` is False — and the header's `git_commit`, its code identity and the ledger's commit and branch all name the framework repository although the first git reads ran with the cwd in ANOTHER checkout (the worktree trap); a capture that asks for the commit history carries it through the header to the row's `code_stand`, and one that does not ask records none (#559) |
| `TestEachPatchStaysWithItsRepository` | a real capture over two dirty throwaway repositories: the strategy repository's patch is kept INSIDE it (`.finiex_run_patches/`, referenced relative to its root) and never copied into the run-patch store, this repository's goes to the run-patch store and leaves no patch directory behind, and a strategy repository whose patch home cannot be written costs that patch — `restorable` false, the diff hash still recorded — and nothing else. The one test class that puts the real foreign patch home back (`real_foreign_patch_homes`) |

## `test_run_tree_pruning.py` — what may never be deleted, and what each selector selects (#482)

A cleanup command is only as good as the things it refuses to touch, so this suite is organised
around the refusals first.

| Class | What it pins |
|---|---|
| `TestWhatMayNeverBeDeleted` | a run with `reporting=expected` and no artifacts survives `--keep-last 1` beside a newer sibling — it crashed before reporting, and that makes it the only record of the failure. Same for a run holding `field_study.jsonl`: raw evidence behind a real-money release certificate. And the preview leaves the tree byte-identical, because showing must be free of consequence |
| `TestTheSelectors` | `--keep-last` counts per scenario set, not across the tree · the always-on `reporting=none` criterion · orphans stay untouched without `--orphans` · a run's own `io/` is never mistaken for an orphan · a header-less directory holding a run's whole declared footprint is ONE orphan, because the pruner takes a run's own directories from the declaration (#621) |
| `TestASweepIsAFamily` | **the sweep is the unit, never the combination.** `--keep-last 1` over two 3-combination sweeps deletes all three of the older one and none of the newer — never 1 of 3, because a half-pruned sweep leaves a `ranked.csv` ranking runs that no longer exist. The sweep directory goes with its last combination, and is never itself classed as an orphan although it legitimately has no header |
| `TestKeepLastCountsPerParentKind` | **the quota is per KIND, because a shared quota belongs to the louder population.** Both parent ids are a prefix plus a timestamp, and sorting them together sorts by the prefix — so `sweep_` outranks `deploy_` on every comparison and a deployment could never be spared while enough sweeps existed, however recent it was. Two sweeps and one deployment under `--keep-last 2`: the AutoTrader sessions survive although they are the newest runs in the tree. The second case shows the selector still SELECTS — the older parent of each kind goes |
| `TestAnEmptyOrStaleTree` | the two states a hand-cleared tree reaches. An empty tree is a no-op that still writes an index. And index rows whose directory is gone are **reported** — the rebuild drops them either way, so a preview that showed an empty report while three rows were about to vanish would be lying by omission. Found by trying it, not by design |
| `TestApplyAndTheIndex` | `apply` removes exactly what `plan` decided · after a prune the index-header invariant holds in BOTH directions · one unremovable directory is reported and does not abort the rest |
| `TestTheLedgerKeepsItsRowsAndSaysWhy` | a prune removes RECORDS, never RESULTS. The pruned run's ledger row survives with its figures untouched and gains a `records_pruned_at` stamp; a run that stays keeps an unstamped row. The two stores have opposite retention on purpose, and the stamp is what stops a surviving row from implying its figures can still be recomputed from entries that are gone |
| `TestWhatIsPinnedOrCertifiedIsKept` | #576: a run whose own header says `certificate` is kept by every selector, `--release-fixtures` included; the current fixture catalog production is kept even with `--release-fixtures`; a superseded verified one is kept until that flag, which then removes exactly the superseded runs and leaves an ordinary run of the same family in place, and `apply` deletes them; a production of an entry the catalog no longer declares counts as superseded; a failed production protects nothing; a run named with `--keep` is kept by every selector |
| `TestARunIsNeverAnOrphan` | a directory holding a run header that the index lost is kept and named, never deleted as an orphan — a rebuild repairs the index; a directory that holds runs is never an orphan, whatever stray file lies beside them, while a leftover directory holding no run still is; a header that cannot be read keeps its run, because no guard can clear it |

The ledger path is injected into the pruner exactly like the index and the roots, and for a
sharper reason than either: this store is WRITTEN, so a suite pointed at a throwaway tree would
otherwise stamp the real books.

The guard test was mutation-checked: disabling the `reporting=expected` branch in the pruner turns
exactly that one test red and leaves the other thirteen green.

`test_booking_periods_report.py` also pins the file/console split: `TestTheFileGetsEverythingAndOnlyTheConsoleIsTrimmed` shows the compact form keeping the heading and the reconciliation while every row goes — including the case that must never be compacted away, a report that does NOT reconcile. `TestTheSectionIsWiredIntoTheSharedRenderer` pins that it renders inside `render_all` rather than after a coordinator's capture, which is where it sat while the simulation's table reached the terminal and nothing else.

## `test_contract_83_migration.py` — a key renamed in its own block and nowhere else

The one-time migration of the stored reports (#582) renames `max_drawdown` on a booking period and
`error_count` on a sweep, while a deployment and a run keep those names. The suite holds that both sides
stay as they are, that only an empty `shutdown_mode` becomes null, that a preview writes nothing and that a
second pass finds nothing. It goes with the migration.

## `test_booking_period_recorder.py` — when a period ends, and what the check costs

The recorder holds a period's state while it is open, and `check_boundary` runs on EVERY tick from
BOTH event sources. The suite has two halves because that fact has two consequences.

The BEHAVIOUR half pins that a day flip seals exactly once and at the market's own boundary: a
forex day flips at 17:00 New York (21:00 UTC in summer, 22:00 in winter) and NOT at midnight, a feed
that goes quiet for two days books both days on the tick that returns, and a unit with no anchor
books nothing at all. Since #476 it also pins where a day ends and which days have a period:
`TestTheSealIsStampedWithTheBoundary` — a late check still closes the day at midnight, and the seal
reads the account before the crossing event, whose move opens the new day's band;
`TestEveryTradingDayGetsItsPeriod` — a day the run never heard from has its row (`tick_count` 0,
the valuation it was left at), a forex weekend and a holiday book no row and leave no hole (the next
period opens at the Friday close), a backtest silent over the weekend books the same rows as a
session whose heartbeat crossed it, a forex session started on Saturday books Sunday's session, and
a market that never closes books its weekend. `TestThePeriodsOrderCounts`: a late check that files
several days at once books the orders to the day that was running, the days it passed over count
none, and the last period takes the rest.

The COST half pins that an ordinary tick does not convert a timezone. It counts the calls to every
conversion the recorder makes — `trading_day_of`, `boundary_opening`, `trade_date_of` — by
replacing them in the recorder's namespace: after the opening tick, a day of ticks adds none, and
after a seal the rest of the next day adds none.

That half is not premature optimisation. Measured 2026-09-22, `trading_day_of` costs 1.52 µs at
UTC and 1.87 µs at America/New_York, so asking it per tick spends 2.3-2.8 s of a 1.5-million-tick
benchmark run against a 23.4 s baseline — about a tenth of the event loop, to re-derive a date that
changes once a day. The cached boundary brings the same check to 0.071 µs. **The behaviour is
identical either way**, which is exactly why the behaviour tests cannot catch the regression:
mutation-checked, the two cost tests go red against the uncached recorder (24 conversions instead
of 1) while all five behaviour tests stay green.

`TestWhatAPeriodOpenedWith` pins the opening equity: the previous period's close, or a unit's
first observed value — and the SAME answer whether the caller observes before its boundary check
or checks first, as both pipelines do on a tick since #476. A first period nothing was observed in
opens with nothing, never with a zero. It also pins the band: the next period's band starts at the
value the seal read, the closing value lies inside its own band even when a heartbeat fill moved
the account without a tick, an unread seal value opens the next period with nothing, and a period
that valued nothing at all has no band. `TestTheTickCount` pins `tick_count`: every tick counts,
valued or not, and the count starts again with each period. `TestEverySealIsHandedOn` also pins
that a listener reads the day that has begun — what the daily loss limit rolls on.

## `test_booking_period_builder.py` — one booking period, from the records inside it

The ledger step. Every case that matters is a trade that CROSSES a boundary, so the file is
organised around the six shapes a trade can have against two periods: wholly inside the first,
wholly inside the second, opened before the first, crossing, still open at the end, and closing
exactly ON the boundary.

The rule under test is that a trade belongs to the period it was **closed** in, window end
exclusive. Two consequences are pinned as properties rather than as examples. The periods
**partition** the records — `Σ trade_count` equals the closed trades and `Σ net_pnl` the realised
total, so nothing is counted twice and nothing falls between. And a crossing trade books its
**whole** result in the later period, which is correct bookkeeping and deliberately not the whole
story about the earlier one: that is why a period also carries its equity band.

One test exists only to stop a plausible shortcut: the period's LOW is tracked, not derived. A
run of 100 → 90 → 120 has a peak of 120, a decline of 10 against the peak that stood then, and a
low of 90 — so `peak − drawdown` answers 110, a value that never occurred.

`TestThePeriodSplitsItsCosts` pins the cost split: commission and swap summed over the trades the
period CLOSED add up to its `total_fees`, the measured spread stands apart, and a trade closed the
next day takes its costs with it.

`TestASessionsEndIsInsideItsLastPeriod` pins the one inclusive end (#476): a close on a session's
last instant belongs to its last period, while the same trade against a day's boundary stays with
the day that opens there. `TestAnUnmeasuredValueStaysUnmeasured` pins that an unread equity and a
curve without its first valuation stay None, and `TestTheLogLine` that the seal's line names its
tick count and says an unread equity rather than printing 0.00.

`TestAPeriodRebuildsItsRatesLikeTheLedger` pins that a period's flows fold through their own table
under the ledger's names, and that its win rate and profit factor come from the very derivations
the ledger rebuilds them with across the periods — one function each, so the two levels cannot
answer differently. A period that traded and lost nothing has no profit factor.

## `test_booking_periods_report.py` — the table, and the line that makes it trustworthy

The reconciliation is the point. A column of period summaries is believed because it agrees with
the figure the run reports by a **different** route (the portfolio aggregate) — two derivations
of one number meeting is evidence, one number printed twice is not. A mismatch is reported rather
than raised: it is the finding the table exists to surface, and a trade realised outside every
period looks exactly like it.

A tolerance test guards the opposite failure: thirty additions do not land on the same last bit
as one aggregate over the same trades, and a table that cried mismatch over 1e-10 would be a
table nobody reads.

`TestEachUnitIsFoldedIntoItsTotal` pins `unit_totals`: one per unit, folded by the ledger's own
reductions — a rate rebuilt from its components (1 winner in 4 trades is 25 %, not the mean of
100 % and 0 %), the opening equity the first period's — unknown when that period recorded none,
never a later period's — and a report total that SUMS the units' closing equities rather than
taking the last row's.

`TestWhatTheTableShows::test_a_period_carries_the_running_decline_and_what_was_open` pins the four
fields a period CARRIES beside what it did (contract 35): the account's running decline and its
share, and what was still open at the seal.

`TestAPeriodThatValuedNothing` pins a period sealed before anything could be valued (#476): its row
carries null equity, band and decline, the report's deepest decline is null, and the table prints a
dash rather than 0.00 — or failing on the missing number, which the renderer did before.
`TestADayThatNeverFellReadsZero` pins the other end: a measured decline of zero prints `0.00`, never
the `-0.00` that `-abs(0.0)` gives.

## `test_signal_report.py` — two planes, and what each may claim

The largest single file after the store, because the signal section is the one that renders
**different things depending on where its data came from**.

| Plane | Backtest / mock session | Live-adapter session |
|---|---|---|
| Provenance, composition, cadence, extent, stream position | read from parquet by `SignalCoverageReport` | accumulated from arrivals by `SignalObservedAccumulator` |
| Gap classification, window coverage | measured against the market calendar | **not applicable — no archive exists** |

`TestArchivePlane` and `TestRuntimePlane` cover the first column; `TestFeedPlane` and
`TestSequencePosition` cover the second.

**`TestFeedClaimsNothingItCannotKnow` is the regression for the whole design.** Both values it
guards would otherwise be produced by a *field default* and read as a measurement:

- an empty gap map rendering as **`no gaps`** — asserting continuity for a series that was never
  analysable
- a `coverage_ratio` default of `1.0` rendering as **100 % coverage** of a window that never existed

Found by the first observation dry run (2026-08-23), which produced no signal section at all: the
builder gated on a scenario map only the mock path ever fills, so the fresh/stale/blind counters
were collected on every one of 977 ticks and had nowhere to go. The tests also pin that the live-transport
cadence is labelled `(producer)` rather than `(measured)` — a session that received three envelopes
has no sample to take a median from — and that the archive path still says `(measured)`, which is
the guard that the sim output did not move.

`TestSequencePosition` pins one rule worth stating on its own: **an epoch restart is not a hole.**
Sequence numbers restart when the producer boots, so the distance across that boundary measures
nothing, and counting it would report a restart as lost data.

## Running the Tests

```bash
python -m pytest tests/framework/reporting/ -v
```

Or via launch.json: `🧩 Pytest: Reporting (All)`.

## `test_index_origin_summary.py` — whose data the index status shows (#647)

The bar and tick index status print whose data an archive holds. For a symbol's bars: the origin
classes and where our own collection takes over, or *not stamped* and no seam for bars rendered
before the stamp. For its tick files: one line per origin class with its files and ticks.

## `test_scenario_details_origin.py` — which SCENARIO read what (#518)

The ledger records per run; this row records per scenario, in the same encoding, so the two can
be compared rather than parsed against each other. The run-level roll-up raises the question a
mixed set poses and cannot answer it — two brokers exist here and they differ on the account
model, the price formation and the market type at once.

| Test | What it pins |
|------|-------------|
| `test_the_three_values_reach_the_row` | the distinct values arrive at the per-scenario grain |
| `test_a_FAILED_scenario_still_says_what_it_read` | the row an early return could have skipped — failing over development data and over production data are different failures |
| `test_the_encoding_is_the_one_the_ledger_uses` | sorted AND distinct: the same files in a different read order must produce the same string, or two identical runs look different |
| `test_the_price_basis_reaches_the_row_at_this_grain_too` | the price basis is read from the BAR index, and per scenario because that is where a mixed archive is visible — a run-level `order_driven,unknown` is true and useless for deciding which scenario's numbers to trust |
| `test_a_scenario_that_read_nothing_reports_empty_rather_than_a_placeholder` | empty is empty, never a stand-in |

## `test_deployment_history.py` — a restarted bot read back as one history (#497)

An AutoTrader session's ledger row is written under its own run id, and until the deployment identity
the ledger's only other reader filtered on `sweep_id` — which an AutoTrader session does not have. So
the row was written and unreachable — a store with no read path. These pin the
grouping and, just as deliberately, what it refuses to do.

The grouping lives in `builders/deployment_history_builder.py` since #539, because the API serves
the same history and two derivations of one deployment are two chances to disagree about what its
drawdown is. The console module kept its two renderers and nothing else; the CLI's output was
compared byte for byte across the move. Comparing two code stands (#559) lives beside it in
`builders/code_stand_comparison.py`: it reads what the rows hold and asks git nothing, so these
tests feed it rows; the real repositories behind a stand are in `test_git_repo_identity.py` and
`test_code_identity.py`.

| Test | What it pins |
|------|-------------|
| `test_sessions_of_one_deployment_become_one_history` | the grouping itself |
| `test_a_one_off_row_joins_nothing` | not even a placeholder group — inventing one asserts a continuity nobody declared |
| `test_sessions_are_ordered_by_start_not_by_arrival` | the ledger is a set of fragments; nothing about a read returns them in order |
| `test_both_currencies_of_a_session_survive` | one run writes one row PER CURRENCY, and both are a real result |
| `test_the_overview_reports_one_line_per_currency` | counting the rows as sessions would report a two-currency bot as twice-restarted |
| `test_each_currency_is_its_own_series` | the first session of the second currency has no predecessor in ITS currency: index, gap and change marks restart per currency instead of measuring against the other one |
| `test_a_changed_operation_is_marked_separately` | a raised stop level is not a different strategy; that separation is why there are two hashes |
| `test_an_unreadable_timestamp_yields_no_gap_rather_than_a_wrong_one` | an unmeasurable duration reported as unmeasured costs a blank; reported as a figure it costs an investigation |
| `test_the_rows_carry_the_running_figure` | the drawdown column is CUMULATIVE — `max()` is the deployment's reduction and a sum double-counts |
| `TestWhereTheOrdersWent` | each session says whether its orders went to the venue, and a switch from a rehearsal to real money is marked; a mix alone raises the advisory, with one strategy and one operation; the overview lists both values and marks the deployment changed; a row recorded before the field says nothing and changes nothing; the console prints the mix above the table, the separator and the list column |
| `TestASessionEndsWithTheRowOfItsClose` | a session books its days while it runs (#476): with only sealed days it has no `ended` and no length, the row of its close ends it, and the gap after a session that never closed is measured between the starts and marked; the heading names the sessions the ledger holds and the never-completed ones without adding the two |
| `TestADeclineIsShownNegativeAndZeroAsZero` | a decline is stored either way round and printed negative either way; a measured zero prints `0.00` in the list and the detail, never `-0.00` |
| `TestADrawdownShareNobodyMeasuredStaysUnknown` · `TestADrawdownNobodyMeasuredStaysUnknown` | a session whose rows carry no drawdown — every day sealed before its account's first valuation — reads as null, never as a decline of zero: its share and its decline are null on the session and the console prints dashes; a deployment's deepest decline is taken over the sessions that measured one, and is null when none did (#476) |
| `TestTwoSessionsOnDifferentCode` (#559) | two sessions that differ only in the strategy repository's commit draw the line and the warning, and identical stands draw neither; the rows read exactly as drawn, and only the console cuts a hash; the line stands after the configuration's separator; each currency compares within itself, and a session of several booking periods is compared once |
| `TestHowFarTheCodeMoved` (#559) | `back N` with the message the rollback went back from; a commit missing from the list and a history nobody read both read unknown; the count reads a longer prefix against a short hash, and two abbreviation lengths of one commit are no change; an uncommitted tree is a change with no count, the same uncommitted changes are the same code, other ones on one commit are a change, and a dirty tree with no digest is never the same; an unreadable commit is its own stand, also against another, is not read as a new repository, and is said; a repository only one of the two sessions used is a change; several other repositories are told apart by their directory; a framework moved to a new tree is the same repository; a row that predates the column draws nothing and hides no change across it |
| `TestEveryDirectionHasItsWords` (#559) | the cases are held to the enum, so a new direction cannot arrive without its form; one commit reads singular, and each direction prints its own form |
| `TestTheCodeSummary` (#559) | it counts the stands and dates the last change; the warning reads as drawn; one stand raises nothing; a rollback adds a change and no stand; a two-currency session is one session; a start nobody can read dates nothing; a stored start with no zone reads as UTC; a start ahead of the reader is no negative age; a change half a year old prints one line and not the block, and the warning stands above the block and the table |
| `TestTheDeepestDrawdownPeriodsOfADeployment` (#529) | each session carries its last reading and its curve's start, keyed by `rank`; the deployment's five are its newest session's per currency, past a session that recorded none, and its list row serves them chosen once; a deployment nobody recorded them for has none; the console prints them under the table, and says when the curve never fell |
| `TestTheListSaysWhichMoved` (#559) | each form of the mark; a code change alone is `changed` with no advisory, a configuration change alone carries no code summary, and nothing moved is not `changed`; the legend names only the marks on the page; a change nobody can date still says `code` |
| `TestTheCommandCarriesIt` (#559) | the real command hands the summaries to both views, so the list and the detail print what the builder derived |
| `TestADeploymentIsListedFromItsFirstSession` (#645) | a session the run index registered and no ledger row of its deployment names has booked nothing yet: it is added with its start and no figures, after the booked sessions, and counted on the deployment's booked row — a summary row of its own with no currency only for a deployment that booked nothing; a sweep parent or an index row without a kind is no session; the list prints a dash and says why, the detail notes it, and the command lists such a deployment and names both stores when it finds none |
| `TestARunThatMeasuredNothingStandsWithoutFigures` (#646) | a run that failed before it measured anything follows the booked series with no figure, no currency and no gap or change mark, its `booking_state` `failed`; it shares one series with the sessions not booked yet, oldest first and renumbered, a start without an offset included; and the deployment's booked row counts them, adds nothing of theirs and prints `+2 without figures (1 failed)`; the detail parts the series with a line naming both, newest first within each |

No threshold anywhere decides what counts as too long a gap: that is a judgement about the
market and the operator's night, not about the data.

## `test_profile_fingerprint.py` — two hashes over one profile (#497)

`param_hash` covers `strategy_config` and is what #512 compares a backtest against;
`profile_hash` covers the operational rest. The property pinned here is that each answers ONLY
its own question — a value answering both would answer neither. A changed safety threshold moves
`profile_hash` and not `param_hash`; a changed strategy parameter does the reverse; a renamed or
moved profile moves neither, because where a file sits is not a property of the run.

The projection (`_plain`) is pinned separately: config blocks come in both shapes the project allows (Pydantic model and dataclass), a
dict is ordered so a reformatted JSON file does not read as a change, and the result stays
JSON-serialisable — the `repr` fallback exists to keep the function total, and a value reaching
it would carry an address and make two identical runs fingerprint differently.

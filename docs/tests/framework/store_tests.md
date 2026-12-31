# Store Model Tests

`tests/framework/store/` — the store catalog and what it prints, the shared index base, the
generic form-A retrieval, and the carry-over envelope (#486).

Run: `python -m pytest tests/framework/store/ -v`
Launch entry: `🧩 Pytest: Store Model (All)`

Architecture: [Data Storage Layout](../../architecture/data_storage_layout.md)

---

## What this suite exists to catch

Three properties that a code review cannot check by reading, because in each case the broken
state and the correct state look identical from the outside:

| Property | Why reading cannot verify it |
|---|---|
| The catalog is **complete** | A store added without a registration looks exactly like a store that was never added |
| An index is **disposable** | A stale index looks exactly like a fresh one until something compares them |
| A **carry-over is keyed by the bot** | A run-keyed carry-over works perfectly until the first restart |

---

## `test_store_catalog.py`

**Catalog completeness.** Every `StoreId` has a registration — this is the assertion behind the
rule that a new store is entered in the catalog in the same change that creates it. Every descriptor carries a
kind, a form, a backend and a root, and says what it is FOR — one line that fits the catalog row
— with a help link whose file exists and whose anchor names a real heading, so renaming a heading
fails here rather than in a reader's browser. A `SPECIAL` store must state *why* it is special, so the kind
is a declaration rather than a loophole. A managed store must carry an index or a note explaining
why it has none. Asking the catalog for an unregistered store is named as an error, never answered
with an empty result.

**Index base.** Uses a small in-test index over a directory of JSON files, so the base class is
exercised rather than one of its subclasses:

- A missing index reads as empty **with its columns**, not as a failure.
- The write leaves no `.tmp` behind — atomicity, verified by absence.
- **Deleting the index loses nothing:** rebuild reproduces the previous frame exactly. This is the
  property the whole store model rests on.
- The `LOGIC_VERSION` is stamped into the parquet's Arrow metadata and read back.
- **A bumped logic version invalidates the file** even though no source changed. This is the blind
  spot the field exists for: a staleness rule keyed on source mtime cannot see a change in the code
  that produced the content.
- An index written before the stamp existed reads as out of date rather than as current.

**Rebuild all.** `rebuild --all` covers every store that builds an index of this model, except the
ones that declare what their rebuild loses — and asks no store that has none. The run-config store
is declared lossy (its index alone knows which file each version came from and when it was first
seen), and rebuilding it without accepting the loss is refused before the index is touched. The
config directory is declared self-healing: its rebuild deletes the file and its next read writes
it again, so the catalog must not answer a rebuild with "rebuild before trusting it".

**Sizes.** A store counted by several patterns counts each file once. A store whose entry is a
directory is measured whole — a run's size used to be its header's bytes — and a store whose
entries hold another store's counts only its own files, so a sweep's combinations are measured
once, as runs.

## `test_store_index_replaced.py`

**An index that vanishes under its reader or writer says so (#650).** Every writer holds the
index's lock, so the file can vanish between two steps of a reader or writer only where something
outside the lock removed it. Each test makes the file really vanish at that step, and none mocks
the error into being:

- a reader finds the index gone between its existence check and the open;
- a second writer's replace takes the one temporary file both writers wrote;
- the ledger index is gone between its write and the date its rebuild sets on it.

Each time the error is still a `FileNotFoundError`, so whoever caught the bare one catches it, and
its text names the index, the step, what can still cause it and that nothing is lost.

## `test_store_index_lock.py`

**A lock per store index (#650): whoever writes it holds it alone, whoever reads it shares it.** The
failures it ends happened between processes, so the tests that matter run real child processes, each
handed every path it uses — a child inherits none of this suite's redirections.

- The lock file stands beside the index and is free after a write; an index that is not there is read
  without one, so a reader creates no file; one instance inside its own hold never waits for itself.
- The note of the process that holds an index alone names it while it holds, and goes with it.
- **Two processes noting runs of one configuration both count.** The run-config index alone holds a
  version's run count and first sighting, so an update lost there is lost for good.
- **Two processes registering runs into one run index keep every row.** Without the lock the second
  writer wrote the index back without the first one's rows: measured 2026-11-20 on the code before it,
  15 of 30 rows survived.
- A reader waits for a writer and reads what it wrote — also one that arrives while the index is missing
  beside its lock file, between the delete and the rename of a replace, where it would otherwise have
  read nothing; a wait that runs out names the holding process.
- Three processes that rebuild one stale ledger index at once all answer with every row. A reader that
  cannot take a stale index alone, or may not write where it lives, derives the rows in memory and
  writes nothing — the read-only home is a refusal injected at the open, because the suite runs as
  root.
- On a data home it may not write, a reader reads an index a writer reached under the lock file that
  writer left, opened for reading only.
- A ledger fragment caught between the two halves of its replace is read again; one that stays
  missing is named.
- A session's run-index update that cannot take the index gives up with a warning naming the rebuild
  command, and the session goes on.

## `test_run_entry_members.py`

**The store's declaration of what a run directory and a sweep directory may hold (#621).** It reads
the declaration alone and takes milliseconds; whether the writers keep to it is the census's question.

- **Complete:** every member id has exactly one member, and every report spec is declared once as a
  file in `io/`. A store that holds another store's entries points at one that declares them.
- **One path, one member:** every member's example path matches its own member, and within one
  pipeline no two members claim the same path; a placeholder never spans a directory.
- **What it promises:** only a member written at the run's END is listed among the run's
  `artifacts` — the rule a deny-list could break, because a file written earlier made a session that
  died before its report read as reported. Only a stream is listed among the stream files, a listed
  member lies directly in `io/` (the run index lists the file names it finds there), a stream
  declares its schema version and nothing else does, each shape is written the way it allows, and
  every member's help link reaches a real heading.
- **A sealed stream is declared whole (#476):** a stream sealed per trading day points at a day
  record that lies in the day's folder at the stream's own path, every day record is the sealed
  form of exactly one stream, and a sealed stream declares its time fields — an empty tuple where
  its lines carry none, never left undeclared.
- **A recorded stream is declared once (#580):** every kind a unit's timeline and window serve is
  declared by exactly one stream of each run type — a session's and a backtest's, read alike — and
  that stream names the one time field its pages are cut by and says whether it is written in the
  order of that time.
- **What the run list serves:** the file names each index column lists are pinned as literals,
  so a renamed constant cannot carry the pin along with it. A change there changes what a consumer
  of the run list reads, so the failure says to raise the API contract first — a pin of a
  contract, not a count.
- **Light:** importing the declaration in a fresh process loads no report model, no reporting
  machinery, no configuration manager and no logger. Every writer may import it, so it may import
  nothing that imports them back.

## `test_run_footprint.py`

**The footprint a run closes with (#621).** A written footprint reads back with every file but
itself. A run with one is closed; without one it is not closed and judges nothing, and a run still
going is running. A backtest never commissioned to report is not held to a close, and an unreadable
footprint is a failed close. Once closed: a file gone since is missing, a file written after is
late — a log that grows is not — a member always written and absent has failed, and a member
written only sometimes is judged by the run's own expectation: skipped when not expected, failed
when expected and absent, unknown — never skipped — when the run said nothing; a member that opens
at a later step of the run reads the step a run stopped before. A file nobody declared is named.
The view gives every state its place and every close its words.

## `test_run_entry_reader.py`

**One run's files by member (#621).** A run is found by an exact match on its id — a pattern for an
id finds nothing — and several runs are looked up in one read of the index; a run that registers
after the first ask is found when asked again. Whether a file is there is asked of the disk, so a
section written before the index lists it is there. A member's path is built only from the
declaration: a missing name part, an extra one, an empty one and one that reaches out of the run
directory are refused, every report section is a member, and a section nobody declared is refused.

## `test_run_dir_reader.py`

**One run directory's files by member (#621).** A member's path, folder and file name are the ones
the declaration gives, and a member in the run directory itself has no folder. The header and a
report section are read by their own readers: a missing header raises, a section is None until it
is written, and one that no longer fits its model raises the validation error. A stream reads, and
has ends, only when it is there — an empty file reads as a stream without records — and the files
of a member with variable parts are exactly the files that are that member — a day record too,
whose own folder is a trading day. How a stream is read across the trading days a session sealed
out of it is pinned in the reporting suite (`test_run_stream_day_records.py`).

## `test_run_entry_paths_guard.py`

**No module builds a run file's path itself (#621).** A layout constant whose value is a part of a
declared member path is imported only by its sources — the constants module, the run and sweep
declarations and the report section specs — and by the modules the test lists with their reason;
the list may only shrink. Such a file name never stands as a literal outside the constants module,
and no path is joined from a section spec's file name outside the section writer. The production
code is parsed once per module; the one-time scripts in `python/experiments/` are not scanned, the
venue probes and the re-import tool are.

## `test_store_durability.py`

**How each store writes, declared once (#632).** Every store has its kind stated once
(`STORE_KINDS`), and the registry's descriptors read it from there; the kind decides durability —
RECORD, CARRY-OVER and ARCHIVE yes, DERIVED no — and every SPECIAL store answers for itself, no other
does. An index writes durably exactly when its store declares that a rebuild loses something. And no
file is renamed into place by hand outside the shared atomic writer: a source walk counts the file
renames (`os.replace` / `os.rename`, and a path's own one-argument `.replace` / `.rename`) per module
in the production code and in the tools that run again (the venue probes, the re-import tool) —
the one-time scripts in `python/experiments/` aside — and holds them to a list of declared
exceptions: each module with its count and its reason. A new rename fails, an exempt module's
second one included, and so does one that went away until its entry is lowered or removed — the
list may only shrink.

## `test_session_storage.py`

**Where a session records, and whether it can (#632).** The roots a session writes come from the
store catalog — every session store has one, the global log is written into its folder — and the
profile places the two carry-overs. The start check writes a probe of one page of data, passes
writable roots with room and leaves no probe, replaces and removes one a crash left behind, and
refuses — naming the store — a root that cannot be written or created (injected, because the suite
runs as root) and a disk below the floor, naming its stores, a folder on it and the floor; every
failing store and filesystem is named in one refusal. The machine reader measures roots on one
filesystem as one reading under its device number, a root not there yet at its nearest parent, and
reports the room a process that is not root may use (`f_bavail`); every session store is measured.

## `test_run_entry_writer.py`

**One run's files written by member (#621).** A member another pipeline writes and a member of
another shape than the method writes are refused. A report section is the bytes the section writer
has always written; an atomic snapshot leaves no temporary file behind; a table is its header row
and one row per record; a stream's header line names its member and the version the declaration
gives it; a log's path is the declared one. Each run stream is named for its member. A sweep's own
files go the same way: the ranking is its declared table, the mount build's log its declared log,
and a member of another shape is refused.

## `test_strategy_files.py`

**A strategy's own files (#621).** A session's file lands in `strategy_files/`, a scenario's in
`strategy_files/<scenario>/`, and a second write replaces the first. A name that would reach out
of the folder or take a temporary write's name is refused; a disk that refuses, a character no
file name or text can hold, content that is no JSON — NaN included — and a run without a directory
each answer False and are said once on the run's channel —
a failed write never ends the run, and a logic the framework wired nothing into writes nothing.
The footprint counts the files per member, never lists them: present when the count holds,
skipped when the strategy wrote none, missing when one is gone since the close and late when one
was written after it.

## `test_store_entry_members_view.py`

What `store_cli.py entry-members` prints, and the Markdown form the
[Store Entry Members](../../architecture/store_entry_members.md) document carries. The document's
two tables are the ones the declaration produces — regenerate them with `--markdown` when this
fails — and every link in them reaches a real heading. Every moment has a label, the console lists
every member, and a store whose entry is a single file says so.

## `test_store_catalog_views.py`

What `store_cli.py catalog` and `rebuild` print, over hand-built rows, so no store on disk decides
the outcome. Each part of a row reaches the reader in its place: the purpose on the store's own
line, the key and the help link in the two blocks underneath, an absent root and an uncountable
store as such rather than as zero. The size column appears only when sizes were measured. A stale
index is listed as a task and one that refreshes itself as a note, never the other way round; a
stale index whose rebuild loses data is not sent to a rebuild at all, and `rebuild --all` names the
store it skipped and what its rebuild would lose. An
advisory appears under its check's title from the validation check catalog — one block per check
however many gates or brokers it names — and a catalog with no advisory prints none.

## `test_store_health_checks.py`

The two dated claims the catalog flags, as findings rather than printed lines: a release gate whose
NEWEST certificate has expired, and a broker fee structure frozen longer ago than ninety days. The
window's boundary is pinned (past it is flagged, reaching it is not), and so is the absence case —
a seed that records no freeze date is not an old one. Each finding is an advisory scoped to the
gate or the broker it concerns. One test runs both checks over this tree's own certificates and
broker configurations at a moment far ahead, which exercises the path from the stores to the
findings and holds every id they emit to the validation check catalog.

## `test_artifact_retrieval.py`

**The spec registry.** Every report artifact binds a `.json` name to a Pydantic model, and no two
share a file name — two specs on one name would silently overwrite each other inside a
run directory.

**Round trip.** `write_artifact` / `read_artifact` return the model the spec names.

**Store retrieval.** A missing artifact is `None` rather than an error; an unknown run is `None`;
a present artifact comes back decoded. An artifact that is present but does not match the current
model is **named** (`ReportArtifactUnreadableError`) rather than escaping as a bare validation
failure — a guard that used to exist for exactly one of the fifteen former getters, and became the
rule when they collapsed into one.

> The collapse had to preserve static typing: `get(run_id, BROKER_ARTIFACT)` is
> `Optional[BrokerReport]` and nothing looser. A runtime test cannot assert a static type, so what
> is asserted is the pair that makes the static claim true — every spec's model matches the
> artifact it names, and the round trip returns that model.

## `test_carry_over_envelope.py`

The envelope round-trips with its payload and its provenance. The writing run is optional, so a
writer without a run identity still produces a valid envelope. **The identity is the bot; the run
id is only recorded** — the distinction #355 turns on, because a restart mints a new run id and a
run-keyed carry-over could then only be found by guessing. An envelope missing its identity is
refused. An empty snapshot is the default rather than an error, since the store writes no file for
one.

## `test_run_completion_audit.py`

Which runs started and never reached their close. A run registers in the run index from its
header, written before anything can fail; the ledger row of its close is the last step. A process
killed between the two exists in one store and not the other, and nothing said so.

Since #476 a session books its trading days while it runs, so a row alone does not say a run
completed. `TestARowOfASealedDayIsNotAClose` pins the rule (`closes_its_run`): a run with only
sealed days is unfinished, the period its end sealed completes it, a row that books no period is a
close, and the reasons read as one table — `session_end`, empty and NaN close, `anchor` and
`operator` do not.

The plain reverse set difference stays **out**. The ledger predates the run index, so it
legitimately holds rows for runs the index never saw — reporting that direction would bury the
one finding under ordinary history. Scoping to a `parent_id` is what lets a deployment name its
own missing sessions, since its session table is built from the ledger and a killed session is
absent from it by construction.

The scope takes a `parent_kind` beside the id, and the tests pin both directions of it: a
deployment asking for `x` must not collect a sweep that is also called `x`, and a row indexed
before the field existed is claimed by NEITHER kind. An unknown kind is not a claim — the same
shape as a missing monotonic stamp yielding no number rather than a wall-clock substitute.

A second, narrower question lives in the same file: a booking whose run directory is gone. It is
not the mirror of the first, and the tests pin exactly where the line runs — the run index must
still KNOW the run (otherwise it is ordinary history), and the row must carry no
`records_pruned_at` (otherwise a prune already accounted for it). Both currency rows of a
two-currency run are returned rather than one per run, which pins the collapse this project has
already measured elsewhere: keeping the first row per `run_id` silently drops the second currency.
The directories arrive as a mapping rather than being read off `RunInfo`, because that model is an
API type and carries no filesystem path.

One test pins a defect caught in review rather than a requirement: grouping by run group must
keep every run, where a dict comprehension keyed on the group silently keeps only the last.

## `test_carry_over_identity.py`

Two bots must not share one carry-over document. The stores file one per BOT under
`<profile name>_<symbol>`, and both halves are free text nothing validates — so a collision is
invisible from inside either store: each asks whether a document belongs to THIS bot, and in a
collision it does, for both. The check therefore runs once across the profile tree at boot,
before anything reads or writes.

**The separator is RESERVED since #538, and the suite pins what that closed and what it did
not.** Both halves sanitise to `[a-z0-9-]`, so the `_` occurs exactly once and two DIFFERENT bots
can no longer collide by accident of where the underscores fall — `btc` + `USD_SPOT` and
`btc_usd` + `SPOT` used to be one file and are now `btc_usd-spot` and `btc-usd_spot`. That was
the dangerous one: the bot that started second read a position book it never wrote.

The sanitiser being lossy is still pinned as a **property**, not as a bug: a filename cannot
carry every character, so `dot live` and `dot-live` legitimately meet. That is one bot written
two ways rather than two bots merging, and it is the reason for a check rather than for a
stricter sanitiser.

**Every profile MUST declare one** — required of every profile since 2026-09-24, one-off
included — and the tests pin the refusal: a profile without a `bot_id` is rejected at boot, a
`--one-off` session is no longer exempt (the route into a collision is copying a profile and
keeping its name, and that copy was exactly what the older continuous-only rule exempted), the
message carries a usable suggestion and shows the identity it would produce (a complaint the
operator cannot act on is one they work around), and a declared one passes.

**A declared `bot_id` takes precedence over the name**, and three tests pin why: it produces the
key, it survives a rename of everything else, and leaving it empty composes from the name exactly
as before — so no profile changes key by the field existing. Without it the identity moves when
the display name does, which is the one rename that silently orphans a bot's position book.

**Nothing is exempt, and one test exists to pin the correction that produced that rule.** The
first version of the check excluded mock profiles on the reasoning that they run no live
executor — which is wrong: `adapter_type: mock` selects the broker adapter (a
`MockBrokerAdapter`); the tick source is `tick_source.type`. Every AutoTrader
session runs a `LiveTradeExecutor` and builds both carry-over stores. Measured 2026-09-21, 15 of
the 16 documents in `data/runtime/cold_start_state/` belong to mock profiles, so the exclusion
would have skipped almost the entire population the check protects. An unknown adapter counts for
the same reason, which is why #209's MT5 will need no change here.

One thing IS skipped: an unreadable profile elsewhere in the tree. This check answers one
question and must not become a second config validator.

One test runs against the SHIPPED profiles rather than a fixture: a collision there would mean
two of the operator's own bots share a position book.

**The check reaches the user algo directories too** (`TestTheCheckReachesTheUserAlgoDirectories`,
#581). A profile there has no `autotrader_profiles` folder above it, so the walk up found nothing
and the check was skipped — for the operator's own bots. The boot passes every configured place a
profile may live; the tests pin a copy caught from either side, distinct ids passing, and a profile
in a temporary tree still compared only with its own tree, because a test's copy of a shipped
profile would otherwise collide with its original.

**One pairing is allowed, and only when declared** (`TestADeclaredContinuation`, #358): two stages
of one bot that run in order, the later naming the earlier in `carry_over_from`. The tests pin the
pair starting from either side and the sweep not calling it a collision — and every way it is
refused: a third claimant, a name that does not match byte for byte, a cycle, two stages with one
name, a purpose other than `certificate` or `fixture`, a mock stage beside a live one (an omitted
adapter counting as the loader's default), two cold-start directories, an earlier stage that
leaves orders resting, a declaration that names no partner, and one that lies in no profile tree,
which is refused rather than skipped. An undeclared collision names the declaration as the
remedy for a deliberate later stage.

## `test_carry_over_continuity.py`

What a boot may do with the carry-over it just read (#358, #598). The store writes by reading first, so
whatever a boot ignores on read, its first write replaces; the tests hold the rules that stand
between that and a session trading against a state that is not its own:

| Class | What it pins |
|---|---|
| `TestADeclaredContinuationReadsACarryOver` | a declaration with the cold start off, or on a study that skips the adoption step, is refused |
| `TestADeclaredContinuationFindsWhatItContinues` | no document, an unreadable one, one in another format, or one another profile wrote is refused, naming the stage to run first; its own document from an earlier run passes without asking the ledger |
| `TestAPartnersDocumentComesFromACompletedRun` | a partner's document is taken only from a run with the ledger row of its close — in both directions — and the refusal says "not completed", never "aborted"; `test_a_partner_whose_ledger_holds_only_sealed_days_refuses` pins that a partner with only sealed days (#476) is still running or died, and refused |
| `TestAnotherProfilesClaimsStopTheBoot` | another profile's document holding an open position or a session key refuses the boot, naming the writer, its run and the name to restore; one that claims nothing may be started over |
| `TestARealMoneyStartNeedsACarryOverOrItsDeclaration` | a session trading real money that finds no usable carry-over — none, unreadable, another format, another profile's — is refused unless its start was declared the bot's first (`--first-start`), and the refusal names the data home and both ways forward; a declared first start that finds a usable carry-over is refused, naming the run that wrote it; a usable one continues without a declaration; a dry or mock session, a study that skips adoption and a session without a cold start are not covered |

---

## `test_run_config_store.py`

Run configs as a store (#538). A configuration that starts a run used to be a file at a path, and
a path is not an identity — so nothing could say two runs used the same configuration, an edited
file left no trace, and a backtest could not name its own strategy identity at all.

Two properties carry the design, and the suite is organised around them.

**The identity is the CONTENT, normalised.** Registering the same bytes twice is one entry and one
frozen copy; reformatting the file is still the same configuration; changing a value mints a
second version beside the first, and that accumulation IS the history. `first_seen` on a known
version never moves, because it is the date the history reads. And the frozen copy hashes back to
its own file name — a record that cannot check itself is not a record.

**Three hashes separate four kinds of change**, which is the reason one hash is not enough:

| the change | `config_id` | `param_hash` | `scope_hash` |
|---|---|---|---|
| a scenario RENAMED | moves | holds | holds |
| a comment added | moves | holds | holds |
| a scenario ADDED | moves | holds | moves |
| a worker's period 14 → 21 | moves | moves | holds |

The first two rows are what the store exists to be able to SAY: different bytes, same meaning.
`param_hash` is the value the ledger carries (#615): a scenario that overrides one parameter is
hashed as the strategy it runs, merged over the global block, not as the fragment it declares; the
order the scenarios are listed in moves nothing, and a disabled scenario counts for nothing. A
profile carries no `scope_hash` at all, because it holds one symbol and no scenario list, and a
hash over nothing would be a claim rather than an absence.

**The index describes its store** — a missing frozen copy is reported, a `LOGIC_VERSION` bump
invalidates, and the rebuild finds every frozen copy while leaving `source_name` empty, because `first_seen` and
`source_path` were observations made at registration and exist nowhere else. The rebuild says so
by leaving them blank rather than inventing them.

**A variant is registered with its base** (#674). A stress variant run's source is the variant
file and its base together: the frozen copy holds both, the base under its own key; the id moves
when only the base changes, and both versions stand in the variant file's history; the row's
`param_hash` and `scope_hash` are the base's own, while its `config_id` is not.

**A version knows which file it came from** (#674) — its path in the project, so two files of one
name and different content have two histories: asked by path the store answers one, by file name
both, each on its own. One content is one version, held by the file registered last. A row older than
the column is read from its `source_path`, and `registered_configuration_names()`, which a run-index
rebuild asks for older headers, leaves out a file outside the project and a document.

**A document without a file is frozen by content** (#547) — the rendered profile and the broker
configuration an AutoTrader session records at its start. The same document is one entry and one
copy in its own subdirectory; a changed one mints a new id; a source kind is refused from content;
it reads back by its id where it is of the kind asked for, and an unknown id or another kind says
so; a rebuild finds both kinds by their directory. And the one property the design hangs on: a
document NEVER answers a lookup by file name — its source columns stay empty, so the profile's
`history()` keeps returning the profile and not its own rendering.

## `test_run_patch_store.py`

The patch of every dirty tree a run ran from, keyed by the SHA256 of its bytes — not by the run
header's `diff_hash`, which digests the changed content (#551). The store makes one
promise — a run from uncommitted code can still be restored to the code that ran — and every
property it rests on fails silently when broken, which is why each is asserted.

**The key is the content.** A patch round-trips byte for byte; a patch filed under a hash it
does not have is refused and leaves nothing behind; equal diffs are one entry however many runs
ran them, and different diffs are two. An empty patch is an ordinary entry, not a special case.
The reference a header carries is the configured root plus the file name, so under the default
configuration it reads `run_patches/<hash>.patch` — and that file name is the key: its bytes hash
to it, which is the check the documented restore makes before `git apply`.

**Written once.** A second put of the same patch does not rewrite the file — asserted on the
inode, because an atomic write REPLACES the file and a rewrite with equal bytes is otherwise
invisible. No temporary file survives a write. A damaged entry is refused on read rather than
served (it would restore code that never ran) or answered with None (which would claim it was
never stored), and the next put of its patch repairs it.

**Reading.** An unknown hash and a store that was never written are both None. A key that is
not a SHA256 digest is refused, because the key becomes a file name.

**Restoration end to end**, against a throwaway git repository: a tracked change and an
untracked file are captured as a patch, stored, the tree reset, and the stored patch applied —
and both files come back as they were.

**A strategy repository keeps its own patches.** `RunPatchStore.inside_repository(<root>)` is
the store under `<root>/.finiex_run_patches/`. Asserted against a real repository: a dirty tree's
patch is kept there, the change is committed with `git add -A`, and the tree reads CLEAN with no
patch in the commit — the directory's own `.gitignore` (`*`) is what makes that hold, and a patch
git could see would refuse the next real-money start. A removed `.gitignore` comes back with the
next put, even one that writes no patch; an existing one is left as it is; this repository's store
writes none. And the suite never writes into a real strategy repository: the session fixture
redirects every foreign home, and one test asserts it for the operator's `user_algos/`.

**A release gate keeps its patch.** Only a session made of release-gate suites alone leaves the
operator's `run_patches/` in place, because its committed certificate names the patch. One daily
test in the same session is enough to keep the redirect, and an empty session is not a release
gate.

**Registration.** The store is a RECORD opened by id, has no index, and its note names #535 as
the owner of its lifetime question. The catalog counts only `.patch` files under the configured
root, never a temporary file. And the suite never writes into the operator's `run_patches/`: the
session fixture in `tests/conftest.py` redirects it, and one test asserts that it does — the
suite runs from a tree that is dirty whenever somebody is working on it.

## Related coverage elsewhere

| Suite | What it covers of this model |
|---|---|
| [Reporting Pipeline Tests](reporting_tests.md) | The artifacts themselves, and `ReportStore` against a real run tree |
| [API Endpoint Tests](api_endpoint_tests.md) | The report endpoints over the generic getter — response shapes unchanged by the collapse |
| [Algo State Persistence](../autotrader/state_persistence_tests.md) | The carry-over store's cadence, corrupt and staleness policies |

## `test_import_timings_store.py`

The measured duration of each import step (#175) — the file the next import's estimate is read
from (`data/runtime/import_timings.json`):

- a missing file has no rates, and a record round-trips through an atomic write that leaves no
  temporary file behind
- a second measurement is averaged into the first, and a step not measured again keeps its rate
- a new unit or worker count starts the average again, because averaging two different
  quantities would describe neither; so does a measurement more than twice or under half the
  stored rate, in both directions
- the file keeps the mode an ordinary write would give it, although it is written through an
  owner-only temporary file
- another schema version, or a file that is not JSON, yields no rates — the estimate is a
  convenience and never a reason to stop


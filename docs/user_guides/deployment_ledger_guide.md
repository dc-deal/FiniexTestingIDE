# Reading a bot across its restarts

A bot you leave running for a month will not run for a month. It will be stopped for an update,
it will die at 03:00 and be relaunched, the machine will reboot. Each of those starts is a
separate run with its own identity, its own report and its own rows in the results ledger — and
by default nothing says they belong together. Open the ledger after four weeks and you find the
rows of eleven sessions that look like eleven unrelated bots, each reporting a drawdown that begins at the
moment it happened to start.

A **deployment** is what ties them back together: one declaration in your profile, and the
sessions of that bot read back as one history with the gaps and the changes visible in it.

**Not in this document:** how the ledger is written, how the run index works, or what the report
pipeline does with a session's numbers. Those are `architecture/data_storage_layout.md` and
`architecture/reporting_pipeline.md`. This one is about the declaration you write and the
history you read.

---

## The one line you have to write

Every AutoTrader profile must declare this block. The loader refuses a profile without it — at
load time, before anything runs:

```json
"deployment": {
  "continuous": false
}
```

`false` — each start of this profile stands alone. This is what a test profile, a field study,
an adapter certification and any one-off observation wants.

`true` — the sessions of this profile are one deployment. Their ledger rows join into one
history. This is what you write on the profile you are actually deploying.

### Why you are not allowed to leave it out

Every other block in a profile has a default, because every other block has a value that is safe
to inherit. This one does not, and both directions cost something:

- **Forgotten on a deployed profile** — the sessions never group. The join key cannot be added
  afterwards, because it is written into each row as that row is written. A month of history is
  unrecoverable.
- **Set wrongly on a one-off profile** — unrelated runs are welded into one history. Annoying,
  and every figure is still there to be read separately.

With no safe value to inherit, the profile has to say. The side effect is worth having on its
own: open any profile in this project and it now states what it is.

---

## What a deployment is, and what it is not

It **is** a declaration that these sessions are one bot's life, restarts and all. It is a name that
rows carry, nothing more.

It is **not** a claim that the sessions are comparable. A deployment survives you changing the
strategy parameters halfway through — it records the change and shows it to you. Judging whether
the two halves may be compared is your job: the history marks the changes it compares, and
[what it leaves out](#what-the-marks-compare-and-what-they-do-not) is yours to check.

It is **not** a mechanism that does anything at runtime. The bot does not behave differently
inside a deployment, and the deployment does not carry the account's risk history either: the peak
equity and the deepest decline travel from one session to the next whenever the profile carries
them over, deployment or not (*And neither flag touches the account's drawdown CURVE*, below). That
is what makes a drawdown reported after four weeks describe four weeks rather than the afternoon
since the last restart.

---

## Reading the history

The report has two halves, and they answer different questions.

**Without an id you get the LIST** — which deployment do I want to open:

```bash
python python/cli/run_index_cli.py deployments
```

```
4 deployment(s)
───────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
deployment                       bot                    bot id               orders to        sessions since                 net P&L      max DD  idle max
───────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
deploy_20261103_090000_a1b2c3d4  ethusd_rehearsal       —                    simulated               1 2026-11-03 09:00            —           —         —
deploy_20260820_090000_5e3f91a7  ethusd_production      ethlive01            venue                   1 2026-08-20 09:00        12.00      -30.00         —
deploy_20260901_060000_ab12c9d0  dotusd_production      dotlive01            venue                   4 2026-09-01 06:00       136.10     -212.75     6.6 d ⚠
deploy_20260712_051500_77c1e4b2  dotusd_production      dotlive01            venue                   2 2026-07-12 05:15      -402.88     -991.40     2.1 d ⚠ code 64 d ago
───────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
— under net P&L = a deployment that has booked nothing: its sessions failed before they measured anything, run before their first seal, or ended before it.
⚠ = the sessions were not all produced by the same configuration; the detail view draws the break.
⚠ code N d ago = the sessions started on different code, last N days ago; the detail view draws each change.
Two rows sharing a BOT ID = one bot restarted with --new-deployment. The older history stays readable.
Open one with `run_index_cli.py deployments --id <deployment>`.
```

Deployments of the **same bot stand together**, newest first. That is what a reset looks like:
`dotusd_production` appears twice because it was restarted with `--new-deployment`, and both
histories stay readable under their own names.

Note what the two number columns do: **`net P&L` adds up across the sessions, `max DD` does
not** — it is the largest of them. The reason is in the detail view below.

**A deployment is listed from its first session's start.** `ethusd_rehearsal` started this morning
and has not sealed its first trading day: it stands with a dash for every figure and for its bot
id, which only a booked day records. At its first seal its row fills in. A deployment whose earlier
sessions booked days and whose newest session has not shows that session in a row of its own,
beside the booked one.

**With an id you descend into one** — what happened inside it:

```bash
python python/cli/run_index_cli.py deployments --id deploy_20260901_060000_ab12c9d0
```

```
deploy_20260901_060000_ab12c9d0 — 4 session(s) · since 2026-09-01 06:00 UTC
────────────────────────────────────────────────────────────────────────────────────────────────
⚠️  THIS DEPLOYMENT SPANS MORE THAN ONE CONFIGURATION
    2 strategy stand(s) and 2 operational stand(s) over 4 sessions.
    The sessions are one deployment because they were DECLARED one — that says they belong
    to one bot, not that their figures are comparable. A drawdown that deepens after a change
    is attributable; a P&L column summed across the change is a number about two bots.
────────────────────────────────────────────────────────────────────────────────────────────────
run id                     started               ran     net P&L  max DD (cum)   share   notes
20260916_060500_8e10a4f3   2026-09-16 06:05   11.8 h       19.60       -212.75   2.05%   idle 4.5 d
·························· STRATEGY CHANGED HERE — rows above and below answer different questions ···
20260911_063000_c07d93b5   2026-09-11 06:30   11.5 h       88.05       -134.10   1.33%   idle 2.5 d
·························· OPERATION CHANGED HERE — rows above and below answer different questions ···
20260908_071500_41ab6e02   2026-09-08 07:15   10.4 h      -12.75       -134.10   1.33%   idle 6.6 d
20260901_060000_9f2c17d8   2026-09-01 06:00   12.0 h       41.20        -58.40   0.58%
────────────────────────────────────────────────────────────────────────────────────────────────
Amounts in USD. Newest first within each series. …
Descend into one session: runs/autotrader/<profile>/<run id>/
```

**A configuration change is drawn as a line ACROSS the table**, not as a mark on one row. It
happened between two sessions, and that is also what it did to the numbers: everything above
the line was produced by a different bot than everything below it.

**Newest first within each series, and each line is keyed by its run id** — because the id is
what the next question needs. A series is the sessions of one account currency, or the sessions
without booked figures, which stand on top; a dotted line names the two series it parts, so an
`idle` or a change mark is read against its own series. The three steps are meant to be walked in order:

```
  deployments                    which deployment do I want?
       ↓  --id <deployment>
  its sessions                   which session do I want?
       ↓  runs/autotrader/<profile>/<run id>/
  that run's logs and reports    what happened in it?
```

`ran` is measured from the session's start to the moment its ledger row was written, so it
carries the few seconds the reports took. A row from before that stamp existed shows `—`
rather than a made-up number.

The warning block is printed **above** the table on purpose. By the time a reader reaches a
`STRATEGY CHANGED HERE` line after row 3 they have usually already added up the column above it.

### The drawdown column is the one that misleads

`net P&L` is per session: session 2 lost 12.75, and adding the column up gives the deployment's
realised result. **The drawdown column does not work that way.** Each row carries the *running*
worst decline against the peak the account's curve has reached so far — across the deployment's
sessions, and before them where the curve was carried over — so session 3's `-134.10` is the same
trough session 2 already reported, not a second one. The deployment's worst decline is
the **largest** figure in the column, never the sum. Adding them here would report -539.35 for a
deployment whose account was, at worst, 212.75 down.

`share` is that decline as a percentage of the peak that stood **at the time it happened**. It
is recorded rather than recomputed, which is why it is not simply `max DD ÷ peak`: by the time
you read it the peak has usually moved on.

### The notes and the change lines, and what they are worth

| Shown as | What it says | What it does not say |
|---|---|---|
| `idle N d` | The bot was not running for N days (in hours below two days) — measured from the END of the previous session to the START of this one | Whether that mattered. A weekend on a forex bot is nothing; five days on a crypto bot may be everything |
| `idle N d between starts` | The same, but the previous session's row is old enough that it recorded no end, so the figure runs start-to-start and **includes that session's own runtime** | Anything more precise. Treat it as an upper bound |
| `STRATEGY CHANGED HERE` | The strategy parameters differ from the previous session | Which parameter, or in which direction |
| `OPERATION CHANGED HERE` | Something operational differs — a safety threshold, an order guard setting, a timeout, the capital declaration | The same |
| `ORDERS TO CHANGED HERE` | The orders went to a simulator on one side of the line and to the venue on the other — simulated fills and real money in one history | How the fills of the two halves compare |
| `code changed here` | The code differs from the previous session in at least one repository. One row per repository names both commits, how far apart they stand and a commit's message | Whether the commit changed anything the bot does |

Changes at one restart share one line: `STRATEGY and OPERATION CHANGED HERE`. The code's line
stands apart, directly below that one when both happen at one restart.

Nothing here is a verdict, deliberately. A threshold that decided *for* you what counts as too
long a gap would be a judgement about your market and your night, made by a tool that knows
neither.

### Why the two change marks are separate

Because they answer different questions, and one combined mark would answer neither.

**Strategy** is what your bot decides: the indicator periods, the thresholds, the position size.
When this changes, the sessions before and after are running different bots, and a backtest
built from the earlier half no longer describes the later half.

**Operation** is everything that changes what a session *does* without changing what it
*decides*: a raised stop level, a different order-guard limit, a changed timeout, a new capital
declaration. When this changes, the strategy is still the same strategy — but the answer to "why
did the circuit breaker not fire on day 19" may have moved.

Were these one hash, raising a stop level would read as a different strategy and put an otherwise
comparable run beyond comparison. The strategy configuration of each session is stored on its
ledger row as the profile gave it, so a tool can tell you `rsi_buy_threshold: 45 → 40` rather than
only "the hash differs".

### A code change draws one row per repository and one dated warning

A `git pull` between two restarts moves no parameter and no setting, so neither mark above sees it.
So a session records, per repository, which code it started on: this repository and every other
one a strategy or a worker came from. That record is its **code stand** (`code_stand` on its ledger
row), and the detail view compares it with the previous session's. Where it differs, the rows stand
between the two sessions (values invented, columns shortened):

```
deploy_20261201_000500_ab12c9d0 — 3 session(s) · since 2026-12-01 00:05 UTC · bot mybot01
⚠️  Code changed 22 d ago (2026-12-09) — 2 code stands over 3 sessions; net P&L adds them up
────────────────────────────────────────────────────────────────────────────────────────────────────────
run id                     started               ran     net P&L
20261216_000700_8e10a4f3   2026-12-16 00:07  167.8 h       19.60
20261209_001200_c07d93b5   2026-12-09 00:12  167.6 h       12.40
··· code changed here ··················································································
    framework  a1b2c3d4 → e5f6a7b8  +3 commits  "Fix the fee rounding"
    strategy   2f054f5a → 7c1e9a0d  +1 commit   "Size the order from the equity"
20261201_000500_9f2c17d8   2026-12-01 00:05  191.6 h        9.20
```

| The row reads | What happened |
|---|---|
| `+3 commits` | The newer session's code is that many commits ahead. The message is the newer commit's |
| `back 1` | A rollback: the newer session's code is that many commits behind. The message is that of the commit it went back from |
| `+?` | The commit moved and nobody can say how far: neither session's recorded commits hold the other's commit, usually because a clone was too shallow ([a deploy](../autotrader/unattended_operation.md#a-deploy--a-restart-into-a-new-code-tree) says how deep it has to be). Both hashes and the message still stand there |
| `uncommitted changes` | One commit with other uncommitted changes on it: a dry run or a mock session, because a real-money start refuses such a tree unless `--allow-dirty` was typed |
| `(new)` or `(gone)` in place of a commit | A repository only the newer or only the older session used |
| `unknown` in place of a commit | Nobody could read it. It is never the same as anything, not even another unknown one, so a strategy in no repository draws the line at every restart: unknown is not clean |

**Every commit counts, a documentation commit too.** Nobody decides for you which commits mattered,
and the message shows at once when one did not.

**The count is read from the record, never from git.** A session of a deployment keeps its last 50
commits on the first-parent line, and the distance is where the other session's commit stands in
that list. So the view needs no clone, it does not change with what is checked out when you read it,
and a commit found in neither list, also one further away than that, reads `+?` rather than a
wrong number.

**One line, because a warning that never ages turns into noise.** The warning block reads a
deployment's whole history, so a code change half a year old would print it on every view, and every
maintained deployment would stand under the same sign as a real strategy change. A code change is
therefore one dated line, above the table and above the block when that prints too. The list says it
in its last column, apart from the `⚠` of a changed configuration:

```
deploy_20261201_000500_ab12c9d0  …   3 …    41.20    -58.40     0.0 d ⚠ code 22 d ago        the code moved
deploy_20260901_060000_ab12c9d0  …   4 …   136.10   -212.75     6.6 d ⚠                      the configuration moved
deploy_20260301_060000_c41d77e2  …  41 …   312.75   -120.40     0.9 d ⚠ · code 181 d ago     both
```

The age is what tells a maintained deployment from one whose code moved last week. The number of
code stands counts distinct ones, so a rollback to an earlier stand adds none.

A row recorded before the column existed has no stand. It draws nothing, in either direction, and
the sessions on either side of it are compared with each other. Nothing is back-filled.

### What the marks compare, and what they do not

Each line compares one thing between neighbouring sessions, read from their ledger rows:

- **strategy** — the strategy parameters as the profile wrote them, without its comments (`param_hash`)
- **operation** — the profile's operational settings (`profile_hash`)
- **orders to** — whether the orders went to a simulator or to the venue (`orders_to`)
- **code** — per repository, the commit and any uncommitted changes on it (`code_stand`)

The `⚠` in the list and the warning block above the table compare strategy, operation and orders
to: "the same configuration" means these and nothing more. A parameter default changed in a worker's code moves
none of them; it shows as the code line, and its commit's message is where you learn of it.
**The broker configuration is not compared.** A session at another fee tier, with the same profile,
draws no line. Each session's ledger row names the code stand and the component versions
(`code_stand`, `decision_version`, `worker_versions`); the broker configuration is named only in the
run's broker section, and the rest of the code's record — each component's package digest, where the
patch of uncommitted changes lies — only in the run header's `code_identity`, both for as long as
the run directory exists. Read them before adding a column up across a restart;
why every run keeps them is in
[A run is a record, and an old one stays true](../introduction_to_the_ide.md#a-run-is-a-record-and-an-old-one-stays-true).

---

## What breaks a deployment

**A session that places nothing hands on what it can honestly claim — and nothing more.** A dry
run or a mock session places no order at any venue, so it never records a session key or an open position book: a successor
inheriting either would trade beside orders that do not exist. The deployment identity is an
identity, true whatever the venue, and every session hands it on. The risk baseline and the
drawdown curve are readings of the account they were measured on, and a rehearsal's account is
simulated — so they go only to the next session of the SAME kind: a session placing real orders
starts its own instead of continuing a rehearsal's, and a rehearsal never writes over real money's.
Real money, a dry run in between, and real money again continue the real account's readings. A
start with `--new-deployment` begins its own as well (#626). What a deployment's history looks like
after a week of such changes: [Changing a Live Bot](changing_a_live_bot_guide.md).

The practical consequence is a good one: **a mock profile CAN rehearse a whole deployment
chain** — start it, stop it, start it again, and read the history. What a mock session cannot show
you is the position book surviving a restart, because there were never any positions at a venue
to survive.

**`--one-off` is the PROBE, and it comes BEFORE the deployment — not during it.** Nobody starts
an algo for thirty days and then goes on holiday. The order that works:

```
1.  write the profile with  "deployment": { "continuous": true }
2.  run it for a day with   --one-off          ← the probe: it trades, it reports,
                                                  and it joins no history
3.  read the report, fix what the day showed
4.  start it without the flag                  ← the deployment begins here
5.  every restart from now on continues it, with no flag at all
```

```bash
# step 2 — the probe day
python python/cli/autotrader_cli.py run --config configs/autotrader_profiles/production/my_bot_live.json --one-off

# step 4 — the deployment starts
python python/cli/autotrader_cli.py run --config configs/autotrader_profiles/production/my_bot_live.json
```

**Past step 4 the flag is REFUSED**, and the refusal names the three ways out. The reason is
worth reading once, because the flag looks harmless: a one-off start of a deployed bot still
trades that account with real money, so its P&L would be missing from the deployment's history
while its drawdown keeps running *inside* that history — the account's risk curve does not care
what stood on the command line. Two columns of one table would then describe different periods.

```
🔗 --one-off refused: this bot already belongs to deployment deploy_20260901_060000_ab12c9d0.
   A one-off start would still trade this account with real money — its P&L would be MISSING
   from the deployment history while its drawdown keeps running inside it, so two columns of
   one table would describe different periods.
     • starting over on purpose?  --new-deployment
     • just trying something?     copy the profile and give it its own `bot_id`
     • only probing before you deploy? that is what --one-off is for, and it belongs BEFORE
       the deployment's first start
```

**`--new-deployment` begins a fresh one.** Use it when the bot is genuinely starting over — a
new account, a new capital base, a strategy rewrite you do not want measured against what came
before. The old history stays readable under its own name.

**Neither flag can create a deployment out of a profile that declares `false`.** The command line
can only narrow, never widen, and that asymmetry is deliberate: an unattended restart re-executes
a command nobody typed, so a deployment declared on the command line would break apart at exactly
the restarts it exists to span — silently, because a missing flag looks like a one-off. The flag
whose absence is expensive lives in the profile; the flags whose absence is harmless live on the
command line.

**Changing the profile does not break it.** The sessions stay one deployment and the change is
marked. That is the point.

### If you forgot the declaration and the bot has been running

It is recoverable, and in two different ways depending on what you want.

**Start over from here.** Pass `--new-deployment` on the next start, or set `continuous` to
`false`, start once, and set it back. Everything from that point forms a new history under its
own name; nothing already recorded is lost or changed.

**Or pull the missed days in.** The rows for those sessions exist — they are simply missing the
join key. A single-use migration can stamp a deployment id onto ledger rows selected by profile
name and time range; `python/experiments/` is where such scripts live, and one of them did
exactly this shape of job on 2026-09-18 when the pipeline column was backfilled onto 586 rows.

**The one thing that closes the door** is deleting the ledger fragment itself. Note that the
run DIRECTORIES may go — the pruner removes them and the ledger row stays, which is why most
rows no longer have one. That is the design working. But `runs/ledger/*.parquet` is the record,
and once a fragment is gone the session it described cannot be joined to anything.

**And neither flag touches the account's drawdown CURVE.** That is deliberate, and it is the
one place where the deployment and the account deliberately part company: the deployment is
about how records are GROUPED, the drawdown curve is about what the ACCOUNT actually did, and
the account does not know what stood on the command line. So a probe started with `--one-off`
still inherits the peak and the deepest decline before it, and still hands them on. Whether the
curve survives a restart at all is decided by two switches of their own: `cold_start.enabled`
lets the session read what its predecessor left, and `safety.persist_baseline` lets it continue
the curve from there. Both are on by default.

The alternative would lose real history. Worked through with three sessions: a bot peaks at
11.000 and falls to 9.500 (−1.500), a probe day takes it to 9.200 (−1.800), and the next
ordinary session recovers to 9.800. With the curve carried, that session reports −1.800 — what
the account really did. With the curve cut at the probe, it reports −1.500, and the 1.800 is
gone for good, because it happened in a session somebody ran with a flag.

---

## A session that never reached its close

A session books each trading day into the ledger as the day seals, and the row of its close is
the **last** step. A session killed before that — a crash, a reboot, a hard stop in the debugger —
keeps the days it sealed, and the row of its close is missing: in the session table it has no `ended`
and no length, and the gap after it is measured between the starts. A session killed before its
first seal has no row at all. It stands in the table with its start, a dash for every figure and
the note `nothing booked yet`, because nothing of it was booked. A session that failed before it
measured anything — refused at its start, say — stands beside it the same way, with the note
`failed before it measured anything`: its ledger row records the failure and no figure.

The run index is what still holds every one of them, because a run registers from its header
before anything can fail. The report reads both and names the difference:

```
⚠️  1 run(s) started and never completed — the ledger holds no row of their close.
   A run registers at START; the row of its close is the LAST step. A session
   books each trading day as it closes, so these may have rows of their sealed
   days. They ended abnormally — or one of them is running right now.
   AutoTrader session — ran, and left no record of its close
     20260918_174713_0dbd978c  2026-09-18T17:47:13  deployment_continuity_test  parent=deploy_...
```

Two things follow, and both matter more than they look.

**The session count above the table counts every session the deployment ran** — the run index
names them, the ledger says what they booked (#645). A session killed before its first seal is
among them, with no figures. The "not completed" count beside it names the runs that never
reached their close, each of them in the table, so it is never added to it; the block below the
table names every one of those runs.

**A session running RIGHT NOW looks exactly the same** — a header, the rows of its sealed days, no
row of a close. The wording says "not completed" rather than "aborted" for that reason; the run
list's `recording` says whether a bot is up.

What the killed session still leaves behind is the carry-over in `data/runtime/cold_start_state/`:
the open position book, the risk baseline and the drawdown curve. So the next session resumes
correctly even though the record of the previous one is missing — the loss is the account of what
happened, never the state itself.

---

## What a row IS, since the ledger books in periods

A row used to be one session. It is now one **booking period** of one unit — for an AutoTrader
session, one trading day of that session. A thirty-day run therefore leaves thirty rows instead of one,
and the deployment view reads them as what they are: a column you can walk down until the day
something happened. Which of a row's numbers add up across those days, and which do not, is in
[Reading the Results Ledger](results_ledger_guide.md).

That is not a reporting preference. It is the reason the run exists: the thirty-day deployment on a
real account is a **parity proof**, and afterwards the same period is backtested and the divergence measured.
With one row per month that divergence is a single number — it says THAT the two differ and
never WHERE:

```
one row per session                      one row per booking period
Session   +412.00                        period   session   backtest      Δ
Backtest  +487.50                           18    +18.30    +18.30      0.00
          ───────                           19    -42.10    +11.80    -53.90   ← here
          diverged by 75.50                 20    +31.40    +31.40      0.00
```

**The session no longer writes a row of its own.** It would be the same money in the same
column twice, and nothing could tell the summary from its own evidence — the deployment history
adds the rows up. The session's total is the sum of its periods, so every existing reader
arrives at the same figure by adding thirty rows instead of reading one.

### Two numbers per period, and they are not the same question

```
net_pnl            what was BOOKED     realised, from the trades closed in that period
final_equity       what the ACCOUNT    read at the seal, including positions still open
  + the equity band  DID
```

They differ by the unrealised movement across the boundary. A position opened on Monday and
closed on Tuesday books its entire result on **Tuesday** — realised is booked — while the
account moved on both days. So a Monday whose `net_pnl` is +60 and whose equity rose by +55 is
not a contradiction: it is a position that was still open and was 5 down at midnight.

The rule matters when you compare: **P&L answers "what did I earn that day", the equity band
answers "what did my account do that day".** The risk-adjusted figures (Sharpe, Calmar) are
built on the equity series, never on the booked P&L — otherwise a position held for ten days
would read as nine flat days and one outlier.

## Where the rows live, and why most runs are gone

The history is read from the results ledger in `runs/ledger/` — one small file per run, plus a
single index over all of them. It is deliberately not the same thing as the run directories in
`runs/autotrader/`, which hold the logs and reports of each session and are pruned much sooner.

So this is normal and not a fault: **most ledger rows no longer have a run directory.** Measured
2026-09-17, 428 of 580 rows had none. The ledger keeps a session's figures long after its logs are
gone — that is what it is for. A history that names a session whose directory you cannot open is a
history doing its job.

**What a pruned row still says, and what went with the directory.** The row keeps the session's
figures, `param_hash` and `profile_hash`, the strategy configuration as the profile gave it, this
repository's commit and the component versions, the commit of every other repository a component
came from (`code_stand`, on a row recorded since that column exists), and what kind of data it read.
The rest lived in the run directory: the header, which names the profile the session was given, the
configuration it ran with (`config_id`, `rendered_config_id`) and where the patch of any uncommitted
code lies; the
broker section, which names the frozen broker configuration (`broker_config_id`); and the warmup
history the session started from. The frozen copies and the patch stay where they were stored, but
after a prune nothing says which session used them. For a run you mean to compare — a thirty-day
session against the backtest of its period — keep its sessions' directories until that backtest
has run.

### The row says when its records went

A pruned row is not silently identical to one whose records are still there. When the prune
removes a run directory it stamps that run's ledger rows with `records_pruned_at`, and the
prune's own output says how many it stamped:

```
  🗑️  14 director(ies) removed
  📇 Index rebuilt — 30 run(s)
  📕 14 ledger fragment(s) stamped — their records are gone, their figures stay
```

The figures are untouched. What the stamp changes is what the row *claims*: a figure in this
project is trusted because it can be recomputed from the entries behind it, and once those are
gone nobody can do that any more. The row saying so is cheaper than a reader finding out by
following a path that is not there.

The stamp records **what we did**, never what is there. A directory removed by hand leaves it
empty, and that case has its own answer: `run_index_cli.py status` reports rows whose run the
index still knows and whose directory has nevertheless vanished with no prune behind it. It is
silent otherwise — an absence somebody recorded is accounted for, and a warning that fires on
every ordinary prune is one nobody reads.

---

## The same history over HTTP

Everything above is also served read-only by the API server, for the viewer and for anything
else that reads rather than prints:

```
GET /api/v1/deployments                                   every deployment, newest first
GET /api/v1/deployments/{deployment_id}                   one deployment's sessions
GET /api/v1/deployments/{deployment_id}/booking-periods   its periods, across all sessions
```

The third one is the whole history at the grain the ledger actually books in: one entry per
trading day for a bot that restarted a dozen times, in one call. Each entry names the `run_id`
that booked it — necessary, because `period_no` is a per-BOT counter that restarts wherever a
session wrote no carry-over floor, so two periods of one deployment can both be number 1.

Two differences from the terminal, both deliberate. The sessions come back **oldest first** — a
life reads forwards, where the table above puts the newest on top because that is the row you
open it for. And the warning block is a field on the response (`advisory`) rather than a banner,
so a client cannot render the table and drop the sentence that says whether the rows may be
added up at all.

A code change is served beside it: `code_changes` on a session row and `code_summary` on the
response, both in the served
[deployments document](../consumer/deployments.md#which-code-the-sessions-started-on). A code change
alone leaves `advisory` null, so `changed: true` with `advisory: null` is an answer a client has to
expect.

The response also carries `unfinished`: the runs of this deployment that never reached their
close. One that sealed a day is in the list with `ended` null; one killed before its first seal
is in it with no currency and no figures. Every run the count names is in the list, so the two
are never added.

**A new deployment is listed from its first session's start (#645).** Before that session seals
its first trading day, the list carries a row for it with `currency: null` and no figures, and the
detail answers with the session in it.

A token needs the `deployments` grant — `deployments:*` for every bot, or one deployment's id
for one of them.

**What the gap field looks like when it matters.** `gap_hours` is derived from two wall-clock
stamps — the end of the previous session and the start of this one — so on a bot that is
restarted for an update it is minutes, and on one that was off over a weekend it is days:

```
run id                     started            ran     net P&L   max DD (cum)   notes
20260916_060500_8e10a4f3   2026-09-16 06:05  11.8 h     19.60       -212.75    idle 4.5 d
20260911_063000_c07d93b5   2026-09-11 06:30  11.5 h     88.05       -134.10    idle 2.5 d
20260908_071500_41ab6e02   2026-09-08 07:15  10.4 h    -12.75       -134.10    idle 6.6 d
20260901_060000_9f2c17d8   2026-09-01 06:00  12.0 h     41.20        -58.40
```

The first session of a deployment has none — there is nothing before it. And a gap measured
`gap_between_starts` contains the predecessor's whole runtime, so it is an UPPER bound and has
to be labelled as one rather than shown as the same measure.

This is also the one field that cannot be produced on demand: a demo deployment generated in
one sitting has real gaps of seconds, because the stamps are real. A long idle stretch is a
thing that has to be waited for, so it is described here rather than manufactured.

## Checking what a session decided

Every session says its resolved answer in two places, and both say the *resolved* one — a
profile declaring `continuous` started with `--one-off` reads `ONE-OFF` everywhere:

- the live display title, beside the symbol
- the session log, as one line near the start:
  `🔗 Continuing deployment deploy_… — this session's ledger row joins that history` (`Starting`
  on its first session) or `🔗 One-off session — its ledger row names no deployment.`

If you are ever unsure what a long-running bot is currently part of, that log line is the
cheapest answer, and it is still there weeks later.

---

## Related

- `algo_state_persistence_guide.md` — what your *algorithm* remembers across a restart, which is
  a separate store with a separate opt-in
- `outage_handling_guide.md` — what happens to an AutoTrader session when its inputs go away
- `../architecture/data_storage_layout.md` — every store this project writes, and why the ledger
  and the run tree retain differently

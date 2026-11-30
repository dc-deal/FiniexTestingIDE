# Unattended Operation — Alerts, the Liveness Ping and the Supervisor

A session that runs for weeks with nobody watching has one failure that looks exactly like
success: **silence**. An OOM kill, a reboot of the machine, a `kill -9`, a hung network stack —
none of them sends anything, and a quiet market sends nothing either. This document covers the
three pieces that turn that silence into a message (#235): **operator alerts** the session sends
about itself, a **liveness ping** whose absence an outside monitor turns into an alarm, and a
**supervisor** that brings a dead process back.

It also covers what a stop has to finish before its supervisor kills it, and what a restart must
survive: a second start of a bot that is still running, a deploy into a new code tree, and a
configuration that changed while a position was open — and the daily check-in, which reads the
session from outside without touching it.

Not here: what the session does when it runs — that is
[AutoTrader Runtime Model](autotrader_runtime_model.md); how a restart picks up the open book —
[Live Execution Architecture](../architecture/live_execution_architecture.md), *Cold Start*; the
full configuration reference — [AutoTrader Configuration](autotrader_configuration.md).

## Before you leave a session alone

1. **Create a Telegram bot** with BotFather (`/newbot`), and send the bot `/start` from the chat
   that should receive the alerts — a bot can only write into a chat that addressed it first.
2. **Write its credential** to `user_configs/credentials/services/telegram_credentials.json`:
   `{"bot_token": "…", "chat_id": "…"}`. The chat id is printed by
   `python python/cli/operator_alerts_cli.py chat-id`, which reads the token from that file and
   never prints it.
3. **Create a check at a monitoring service, one per bot** — healthchecks.io works out of the
   box (free for 20 checks, open source, self-hostable): period 10 minutes, grace 30 minutes, with
   e-mail on down. The mail then comes about 40 minutes after the last ping, so a restart or a
   deploy stays quiet; a session that ends FAILED, a crash included, still pings its fail URL, and
   that alarm comes at once. Write its URLs to
   `user_configs/credentials/services/liveness_<bot_id>.json`:
   `{"ping_url": "https://hc-ping.com/<uuid>", "fail_url": "https://hc-ping.com/<uuid>/fail"}`.
   One check per bot, because two sessions pinging one check would each vouch for the other's
   hung loop; `operator_alerts.liveness.credentials_file` names another file where needed.
4. **Switch both on** in the profile:
   ```json
   "operator_alerts": { "telegram": { "enabled": true }, "liveness": { "enabled": true } }
   ```
5. **Run the check** on the machine that will run the session:
   `python python/cli/operator_alerts_cli.py check --profile <profile>` — one test message and one
   ping, each reported as it went. The fail URL is not exercised: it would raise the monitor's
   alarm. At every session start the same check of the chat runs again — the chat shows "typing"
   for a moment — and a token or chat the bot may not use refuses the start.
6. **Put the process under a supervisor** (below), and decide `cold_start.adoption_mode` with it.

Both credential files are secrets: the token can post as the bot, and the ping URL can fake a
liveness ping. They stay in `user_configs/`; the tracked copy is a placeholder the session refuses.
A test run reads only the tracked copy, so it never reaches your bot or your monitor.

A **mock** session switches both off unless its profile switches them on itself — switched on in
`user_configs/app_config.json`, they would otherwise reach every test replay and feed the live
bot's monitor check.

## The daily check-in — how the session stands, read from outside

Once a day, from your own machine, five reads answer whether everything runs to plan. None of them
reaches into the session; each reads what the session recorded, through the API of the machine it
runs on:

```
1  GET /api/v1/activities                                   is the session's process alive?
2  GET /api/v1/reports/runs/{run_id}/state-frames/latest    how does it stand, how old is that,
                                                            what does its process hold?
3  GET /api/v1/machine-resources                            how full is the machine?
4  GET /api/v1/reports/runs/{run_id}/order-events           what happened to its orders?
5  GET /api/v1/deployments/{deployment_id}/booking-periods  what did each trading day book?
```

The second is the session's own latest state frame: its account, positions and resting orders,
worker outputs and decision, with `age_s` and `recording` — `current` while it writes on its
cadence, `stopped` when its frames stop without an end (the first read tells whether the process
died or hangs), `ended` once it wrote its last frame, with how it ended beside it. `first_frame`
beside the latest frame's `process_memory` is the memory's growth since the start — a leak shows
there, long before it fills the machine. The fifth answers for completed sessions only: a session
books its periods at its end, and yesterday's period of a session still running reaches you as the
daily close over Telegram (below). What each field means is the served document
[state frames](../consumer/state-frames.md).

## What the operator hears

Symptoms, not causes — every message either needs the operator or ends a state that did. A
symptom is one **alert episode**: its message goes out when it starts, and its all-clear only once
it has stayed away for `all_clear_after_s` (300 s by default). A breaker or a feed flapping around its
threshold therefore sends two messages, not one per crossing, and the message in between stays
true — a recurrence before the all-clear keeps the episode open.

| Moment | Mark |
|---|---|
| The session started — live, dry run or mock replay, run id, the commit of every repository | ✅ |
| STARTUP FAILED — a step of the start broke | ⛔ |
| STARTUP REFUSED — a step of the start declined, quoting why: a restart that may not adopt under `operator_confirm`, a Field Study account that holds a resting order | ⛔ |
| REFUSED AT THE FIRST TICK, and what had been sent before it | ⛔ |
| RUNTIME ERROR — the session aborted, and how many ticks it had processed | ⛔ |
| EMERGENCY STOP, and EMERGENCY STOP incomplete — check the account by hand (only when closes were sent; kept spot holdings are said in the first message) | ⛔ |
| EVENT LOOP STALLED — the process is alive and not trading; with Telegram on, also when the liveness ping is off | ⛔ |
| SESSION CRASHED while shutting down — the report may be incomplete | ⛔ |
| The liveness ping was refused (wrong URL, deleted check) / its fail URL was refused | ⛔ / ⚠️ |
| Safety circuit breaker — new entries blocked / cleared | ⚠️ / ✅ |
| Entries held — the start found orders of another owner on the bot's instrument while the account is declared exclusive: the session runs, manages and closes its position and opens nothing new, its resting entries cancelled; and whether it lifts by itself or only at a start with `--attended`. Or the money record could not be written: its lines wait in memory and are written again every `storage.stream_sync_interval_s`. Or the start found a fill of its own the book does not hold, or could not finish reading the venue's closed orders — only a start with `--attended` lifts it (*A fill the book does not hold*) / Entries lifted — those orders are gone, or the operator accepted them; or the kept lines are on the disk; or the operator lifted the hold over a fill | ⛔ / ✅ |
| Disk low / recovered — free space on the disk of the session's stores below `storage.warn_free_gb`, naming a folder on it and its stores; recovered once it has stayed above for the all-clear period | ⚠️ / ✅ |
| Market data stale / fresh again — including no first tick within `market_data_stale_after_s` of the loop's start, a feed that never connected | ⚠️ / ✅ |
| A signal input stale / fresh again | ⚠️ / ✅ |
| A trading day closed — its booking period: trades, net P&L and the open part, fees, equity at the close and at the open, the deepest dip; `daily_digest` switches it off. Days one late check closes together — a machine that slept, a clock that jumped — are the first day in full and one message for the rest, naming their span | ✅ |
| A stop's wait ran out — no answer for an order: recorded unaccounted, it may still fill at the venue, and the session keeps stopping | ⚠️ |
| The session ended — its grade, exit code, why it was asked to end, what its stop waited for, duration, ticks, trades, net P&L and the open part, errors logged | by grade |

An abort or a refused start is one message, sent at once, before the shutdown — not a second one
at the end. A single reconnect is not on the list: when it matters, the market data goes stale,
and that is.

```
⚠️ Safety circuit breaker — new entries blocked
max_drawdown_abs (412.50 > 400.00) · 1 position(s) open, kept
eth_daily · kraken_spot ETHUSD
2026-10-20 03:12:05 UTC
```

The last two lines name the speaker, so several bots can share one chat, and the UTC time the
session raised it — a message may arrive later when Telegram asked us to slow down. Each has a
line of its own, because a phone breaks a long last line wherever it likes.

**The day's close is one record, distributed.** At the market's trading-day boundary the session
seals a booking period; its ledger row is the record the reports and the API read, and the session
log carries the same period in one line the moment it is sealed. The message renders that period
for the operator and computes nothing of its own:

```
✅ Day closed — 2026-10-20
Trades: 3
Net P&L: +12.40 USD
Fees: 1.85 USD
Equity: 1,000.00 → 1,012.40 USD
Deepest dip: -8.20 USD
eth_daily · kraken_spot ETHUSD
2026-10-21 00:00:05 UTC
```

One figure per line, in the account currency; a position still open adds an `Open P&L` line
beside the realised one, and a day the session only started in opens with a `Covers: from 14:32
UTC` line, because its figures are the rest of that day, not all of it. The session's own end
reads the same way — its reason, its duration, its ticks, its figures — and the reason is whoever
asked: a strategy, a hard stop, an operator's Ctrl+C or a supervisor's SIGTERM.

**What it never does: block the session.** The session hands a message to a queue and goes on;
a thread of its own paces the messages, honours Telegram's `retry_after`, and retries through the
connection ladder ([External Connection Policy](../architecture/external_connection_policy.md)).
An outage costs that one message. A refused token or chat closes the channel for the session,
said once in the session log — so the run is graded with errors rather than looking clean. A
full queue drops the oldest alert below CRITICAL first, and says so when it starts. What happens
to the closing message itself is in the session log only: it goes out after the run was graded.

**What was sent is in the run's own log.** Every message the channel accepted leaves one line in
the session log — its kind, its title, when the session raised it and when it went out:

```
📣 Sent day_closed · ✅ Day closed — 2026-10-08 · raised 00:00:05, delivered 00:00:06 UTC
```

The figures are not repeated there: a message is rendered from the run's records — a day's
close from its booking period, the end from the run's report — and those records are what to
open when a number needs checking. A message that never went out leaves no such line.

## A stop — what it waits for, and the kill it has to fit under

A supervisor stops a session with a signal and kills it after a period it never tells the process.
An order sent a moment ago has no answer yet at that signal: booked at once, it reads as lost while
the venue fills it, and at spot the next session starts from a carry-over that says flat, beside a
coin, and can buy again. And a stop that runs longer than the supervisor allows dies before its
ledger row: with the venue unreachable it takes about 105 s at spot and 153 s at margin, with no
order at all (2026-10-30, arithmetic from the configured timeouts, not measured).

So a normal stop waits for what is on its way, and a declared kill bounds what it spends. SIGTERM, a
first Ctrl+C and a strategy's normal end wait. A hard stop, a crash, a second Ctrl+C and a tick
source that ran out do not. This section is what you set and what you read; what happens to each
order, and why in this order, is [Session
End](../architecture/session_end_policy.md#orders-on-their-way--a-normal-stop-waits-for-them-630).

```
signal, or the strategy's own end
  the loop's last pass
  wait for the orders on their way      order_wait_s, shorter under a declared kill
  session-end event                     the logic has heard what the wait booked
  wait for what the event sent          the rest of the same order_wait_s
  feeds stopped                         signal_transport_join_s · tick_thread_join_s
  carry-over written
  orders: worker stopped, last answers
    read, resting orders cancelled      request_worker_join_s · each venue call asks the budget
  carry-over written again
  venue's last read                     each part asks the budget
  display stopped                       display_join_s
  reports and the ledger row            what reserve_for_records_s keeps free
  closing message, last ping            alert_flush_s
```

### Declare the kill beside the unit that sets it

No supervisor tells a process how long it has, so the number stands in two files, and whoever
changes one changes the other:

```json
"shutdown": { "supervisor_kill_after_s": 80.0 }
```

It is the time from the signal to the kill that reaches the process first: 80 for `docker stop -t
80` inside a unit with `TimeoutStopSec=90`, the unit's `TimeoutStopSec` where the unit runs the
session directly. The whole block, `autotrader.shutdown`, is listed in [AutoTrader
Configuration](autotrader_configuration.md#configuration); it is neutral in the composite
definition, so changing a timeout changes nothing the run is compared as.

Undeclared, no budget applies and each wait keeps its own bound. Declared, a reserve stays free for
the reports and the ledger row, and every step ahead of it asks what is left:

| Step | With too little time left |
|---|---|
| The wait for orders on their way | ends sooner: it leaves what the joins and the alert flush can still spend, and the reserve |
| A cancel, and the read after a refused one | is not made; the order takes the route of an unconfirmed cancel, unaccounted, with an ERROR that says why |
| Each part of the venue's last read | gets one attempt where one fits and the whole ladder does not; where not even one fits it stays unread, named by an ERROR |

What the reserve has to cover is small on a healthy disk. The reports and the ledger row of a whole
mock session took 0.08 s for a single day, 0.14 s for 31 sealed days with the same 3 trades, 0.23 to
0.29 s with 93 trades and 0.71 s with 619: they follow the trades more than the days (measured
2026-10-31 on the development container, 16 cores under load, its own ext4; a state frame per minute
included, a live feed's tick stream not). The default reserve is far above that, which leaves room
for a slower disk.

The start adds the settings up. It warns on the session's record and on the console, and never
refuses: a stop that may run out of time is no reason not to trade. Its findings are
`shutdown_waits_beyond_kill`, `shutdown_kill_undeclared` for an unattended live session that
declares nothing, and `shutdown_order_wait_below_poll` for an `order_wait_s` below the broker's
`poll_interval_ms` plus a second, which can miss an order's second status read ([Warnings and
errors](../architecture/warnings_errors_tiers.md#what-the-autotrader-validator-checks-and-what-it-deliberately-does-not)):

```
⚠️  The waits of this session's stop do not fit its declared kill: joins and alert flush 26 s + order wait 30 s + reserve for the records 15 s = 71 s, supervisor_kill_after_s 45 s. The wait for orders on their way is cut short to fit, and what still overruns dies with the process. Shorten autotrader.shutdown or give the supervisor more time.
```

### A wait that runs out

`order_wait_s` covers a normal fill, about 2 s measured in May 2026 and up to 8 s estimated, and
most of a lost answer, 21 to 41 s estimated (2026-10-30). What is still unanswered after it looks
like this in the journal, here under a kill that shortened the wait (real lines from a mock session,
2026-10-31):

```
🛑 SHUTTING DOWN · SIGTERM 17:30:49 UTC · decisions stopped · kill in 45.0 s (supervisor)
⏳ Stop: 1 order(s) on their way, waiting up to 5.9 s
⏳ Stop: waited 5.0 s of 5.9 s · market BUY 0.01 BTCUSD · on its way 5.0 s · venue has not answered
⏳ Stop: the wait ran out after 5.9 s with 1 order(s) on their way
⏳ Stop: 1 order(s) recorded unaccounted, 0 left to the cleanup
```

and like this in the alert it sends at that moment:

```
Stop is not clean — no answer for an order after 5.9 s
market BUY 0.01 BTCUSD · pos_btcusd_1 · venue has not answered
Recorded UNACCOUNTED; it may still fill at the venue.
The session keeps stopping, kill in 39.1 s (supervisor).
Check the account after the stop.
```

Two endings are no unanswered order. A part the venue's last answer shows executed is booked as the
order's fill, and only the rest is unaccounted: its line in the alert says `0.004 executed and
booked, no answer for the rest`. An order the stopped worker never sent never reached the venue: it
ends `cancelled`, with a WARNING that it never left this process, and is not in the alert.

- **The record:** the order is `unaccounted` with end reason `session_end`, with one ERROR per order
  on the session channel, and the logic hears it before the session-end event. Whatever the venue
  can still say is asked first, so an order with a reference gets its read. An unknown outcome stays
  unknown, never `rejected`, and the write is not repeated.
- **The grade:** `FINISHED_WITH_ERRORS`, exit 3, so a unit with `RestartPreventExitStatus=2 3` does
  not restart it: a person looks first. It is no failure of the session, so the monitor gets its
  ordinary last ping and no fail ping.
- **What you do:** read the account at the venue before the next start. At spot a fill found there
  is in no carry-over: the next session starts flat beside the coin, reads no balance, alerts
  nothing and may buy again. Finding such a fill at the next boot by its client key is not built. At
  margin the next session reads its positions from the venue.

The ends that do not wait reach the same record without the alert: what they leave on its way is
booked unaccounted in the cleanup, with an ERROR per order. A kill leaves it with no record at all,
and so does a second Ctrl+C, which ends the process at once.

A declared kill needs room for one venue call on top of its reserve: with less than
`reserve_for_records_s` plus one socket timeout left, 30 s at the defaults, no cancel and no end
read goes out, so resting orders stay at the venue and the stop exits 3. The start's warning says so.
One venue call is counted at the larger of the broker's two socket figures,
`broker_transport.request_timeout_s` and its `connection.request_timeout_s`, and at twice that while
a request worker whose join timed out is still inside a call, because the adapter makes one call at
a time.

## A stop — what it says while it runs

A stop can take as long as its supervisor allows, and with an order on its way or a venue gone quiet
that can be a minute. A session that says nothing in that minute reads like one that hangs, and a
dashboard saying RUNNING beside a dead stream reads like a fault. So every surface reads one status:
what asked for the stop and when, what it waits for, what it still has to do, and until when.

The live display stays on through every wait, up to the venue's last read. The panel stands on top of
each layout, where a frame cropped by a short terminal does not reach it, the status line says
`SHUTTING DOWN`, and the CONNECTION panel calls a source the session stopped `stopped on purpose`:

```
🛑 SHUTTING DOWN · SIGTERM 14:22:42 UTC · decisions stopped
   Waiting for   market BUY 0.12 ETHUSD · on its way 4.2 s · venue has not answered
   Still to do   carry-over · 0 orders to cancel · venue read · reports · alerts
   Order wait    4.2 s of 30.0 s, then: booked unaccounted, reported, session ends itself
   Kill          in 75.8 s (supervisor)
```

`Kill` stands only where `supervisor_kill_after_s` declares one. It reads `overdue by 2.0 s
(supervisor)` once the declared time has gone by, which says the declaration is too short. A stop no
signal asked for, a strategy's own end, keeps to the same time, but no supervisor's kill is coming:
`not signalled, the stop keeps within 75.8 s`. `Order wait` names what follows its end by what it
waits for: a market order is booked unaccounted there, a resting one is `left to the cleanup`. With
nothing on its way, `Waiting for` and `Order wait` are gone and a `Now` line names the step in
progress. A thread that outlasts its join, the tick source's or the display's, is said by a WARNING
on the session channel, and a display that fails hands the console back to the lines.

Under a supervisor there is no terminal, and the session's loggers buffer their console until the end.
So the same status goes out line by line, flushed, wherever no display holds a terminal, and always to
the session log. A display with no terminal, which is what a supervised session with the default
`display.enabled` has, shows only its last frame and does not count. A signal handler writes none of it,
because a print there can raise on the very write it interrupted; the first step says what asked:

```
🛑 SHUTTING DOWN · SIGTERM 14:22:42 UTC · decisions stopped · kill in 79.8 s (supervisor)
⏳ Stop: 1 order(s) on their way, waiting up to 30.0 s
⏳ Stop: waited 5.1 s of 30.0 s · market BUY 0.12 ETHUSD · on its way 5.1 s · venue has not answered
⏳ Stop: market BUY 0.12 ETHUSD settled after 7.2 s: executed
⏳ Stop: nothing on its way any more after 7.2 s
🛑 Stop: stopping the feeds
🛑 Stop: carry-over · still to do: 0 orders to cancel · venue read · reports · alerts
🛑 Stop: 0 orders to cancel · still to do: venue read · reports · alerts
🛑 Stop: venue read · still to do: reports · alerts
🛑 Stop: reports · still to do: alerts
🛑 Stop: alerts
```

A stop that begins sends no message: a deploy must not page the operator each time. Only a wait that
runs out does, and the closing message then carries one line on what the wait came to:

```
Stop: waited 5.2 s for 1 order, filled and booked
Stop: waited 0.2 s for 1 order, filled in part, the part booked
Stop: waited 30.0 s for 1 order, no answer for 1, recorded unaccounted
```

The state frames stay out of it. A frame is the running algo's record and a served shape, and the
verdict `stopped` comes after `stopped_after_cadences` cadences, long after a supervisor's kill.

## The liveness ping — the alarm the session cannot send

Every alert above is sent by the session about itself, which covers one class of failure: the
process is alive and notices something. The ping covers the other class. It goes out every
minute — but only while the **event loop** has come round within `loop_stall_after_s`:

```
  event loop (every pass)            liveness thread (every interval_s)        monitor
  ──────────────────────            ──────────────────────────────────        ─────────────────
  stamp loop progress   ───────►    loop passed recently?
                                      yes → ping            ───────────►     last_seen = now
                                      no  → stop pinging,
                                            fail URL once,  ───────────►     ALARM at once
                                            alert the operator
                                                                             no ping for
                                                                             period + grace → ALARM
```

A ping sent because the PROCESS is alive would report a hung loop as healthy — the one failure no
supervisor sees, because nothing crashes and nothing exits. The watch ends with the loop: a
shutdown that takes longer than `loop_stall_after_s` is a shutdown, not a stall, and a stop's wait for
its orders stamps the loop as it goes. A session that ends FAILED pings the fail URL, so the alarm
comes at once; any other end of a loop that passed, a stop whose wait ran out among them, sends one
last ping, and the silence after it is the monitor's to read; a session refused before its loop
vouches for nothing and sends none, so the monitor raises its alarm after the grace period; a crash
while shutting down pings the fail URL too. A kill sends nothing and waits for period and grace.
**Stopping a session on purpose for longer than period and grace: pause the check at the monitor**,
or it will raise its alarm once they ran out. A restart inside them sends no mail, so a gap that
short shows only in the data. A refused ping URL stops the pings — the monitor then reports the
session silent, which is the right answer to a check that no longer exists; a refused fail URL
stops only the fail pings, and the ordinary pings go on.

**Measured on an unattended dry-run session on a small server (November 2026, period 10 min, grace
30 min).** A session frozen with `kill -STOP` raised nothing itself: its own watch was frozen with
it. The process stayed listed as running, and the run list read `recording: stopped` after about
three minutes. The monitor raised its alarm 40 minutes after the last ping, which is how long a hung
session went unnoticed. Resumed, the session reported the stall at once, with the time it had
stood, reconnected its feed within 11 s and pinged again a minute later; the monitor's own "back up"
message counts from its alarm, not from the freeze. The check was then shortened to a period of
5 min and a grace of 10 min, which brings the same alarm to about 15 minutes.

With the ping off and Telegram on, the same watch runs without pinging: a stalled loop still
reaches the operator. What it cannot report is a process that died — that silence is the ping's.

Optionally the pinger also rewrites a `liveness_stamp_file` with the time of each ping, for a
watcher on the same machine.

## The supervisor — bringing a dead process back

The ping says the session is gone; a supervisor brings it back. **It restarts a crash, never a
decision** — and the exit code says which one it was:

| Exit | The session | Restart |
|---|---|---|
| 0 | ended because it was asked to | no |
| 1 | did not complete — an uncaught exception | yes |
| 2 | ended in an emergency — a hard stop, a runtime error, a start that failed for good, a second start of a bot that already runs | no |
| 3 | finished but logged errors — a start the cold start refused among them, and a stop that got no answer for an order | no |
| 75 | a start that failed for a passing cause — the venue did not answer within its budget, or the first tick came before it had committed its bar | yes, after a pause |
| killed — `kill -9`, an OOM kill | ended by the operating system | yes |

Each of 0, 2 and 3 needs a person, and a restart repeats it. Exit 75 does not: a timeout at the
start after a nightly reboot is gone a minute later, and a venue's maintenance window ends; left
down, either would cost a trading day.
The code is the one `sysexits.h` reserves for a temporary failure. **Nothing carries a hard stop over
to the next session:** after one, a restarted session takes over what was kept and trips the stop
again at its first valued tick — or, when the risk baseline is not carried over, starts from the
drawn-down value and trades on. A supervisor that restarts exit 2 turns the hard stop into a
loop or into a pause. A refused start refuses again.

- **On a Linux server** — systemd says it in three lines of the unit: `Restart=on-failure`
  restarts a crash, a kill and exit 75, `RestartPreventExitStatus=2 3` keeps the session's own
  decisions down, and `RestartSec=60` puts a minute between two attempts — without it systemd
  starts again at once and gives up after five quick failures. From systemd 254 on,
  `RestartSteps=` and `RestartMaxDelaySec=` let the pause grow while the cause lasts. Exit 0 is
  not restarted anyway, and `systemctl enable` brings the session back after a reboot.
- **Not natively on Windows** — the session runs on Linux: a server, WSL or a container. The lock
  that keeps one bot from running twice is a file lock of the POSIX kernel.
- **In Docker** — the restart policies decide on whether an exit code is zero, not on which one:
  `unless-stopped` restarts every end and `on-failure` every non-zero one, a hard stop included.
  Neither fits; restart a session in Docker by hand after its alarm, or run it under a supervisor
  that reads the exit code. Docker Desktop must itself start when the user logs in.
- **Task Scheduler alone is not enough**: its restart triggers on a FAILED run, and a hung
  process never ends. That case is the liveness ping's.

**One bot runs once.** A second start of a bot whose session is still running is refused before
it reads or sends anything — exit 2, not restarted — with a message naming the running session's
run, its process and the lock file. systemd never starts one unit twice; the refusal is for
everything else: a start from a second terminal, a manual start after a liveness alarm while the
hung process lives on, two units for one bot, or a deploy's new code tree started before the old
session has ended. The lock lies beside the bot's carry-over and is held until the session has
written its last record; the kernel drops it with the process however that ends, so there is
never a stale lock to clear.

**Measured on the same session (November 2026, the systemd unit above).** `kill -9` ended the
process at once (exit 137), with no record of its end. systemd started the session again exactly
60 s later, and its tick loop ran 4 s after that; the lock was free, because the kernel had dropped
it with the process. The new session continued the carry-over the old one had last written at the
day boundary and took the next decision on time. The monitor raised no alarm, since a gap of about a
minute lies far inside period and grace, so the kill shows in the data only: the day's seal covers
the new session's part of that day, and what the old session recorded that day before the kill
stays unsealed in its run.

**The restart and the adoption are one decision.** A session that starts restores the previous
session's position book whatever the adoption mode (at spot, in a real-money session — a dry run
restores none); what the adoption may refuse is the start itself, over an ORDER. When an order of
ours still rests at the venue, `cold_start.adoption_mode: operator_confirm` asks a person, and a
session started without `--attended` has nobody to ask: it refuses to start rather than trade
beside an order it cannot account for. A refused start restores nothing — the book waits on disk
for the next start, and the holding sits at the venue unmanaged, protected only by a stop the venue
itself holds. At 03:00, unattended, that is a bot that stays down until somebody reads the alert.
The STARTUP REFUSED alert tells you, quoting the cold start. Whether a restart may adopt such
orders on its own (`adoption_mode: auto`, or a decision logic that accounts for each of them by
name) is the profile's decision, made before the run, not discovered during it. A bot that rests
nothing — market orders only — restarts the same way in both modes.

**A restart runs what is on disk.** The supervisor starts the same command again, so the restarted
session runs the code and the profile it finds at that moment, and records both in its own header.
A real-money start refuses uncommitted code, but a clean new commit — a `git pull` between two
restarts — passes. It does not pass unseen: the started alert names the commit of every repository,
and the deployment history draws the change between the two sessions, one row per repository, with
a dated warning above the table
([Deployment & Ledger](../user_guides/deployment_ledger_guide.md#a-code-change-draws-one-row-per-repository-and-one-dated-warning)).
That reports the change and stops nothing. A backtest of the whole period runs at one commit. For a
run you mean to compare, leave the checkout, your strategy's repository and the profile alone until
it ends, or compare each stretch between two such rows on its own: each session's ledger row names
the commit of every repository a component came from, and its run header's `code_identity` holds the
whole record — see
[A run is a record, and an old one stays true](../introduction_to_the_ide.md#a-run-is-a-record-and-an-old-one-stays-true).

## A deploy — a restart into a new code tree

A fix during a long run is a deploy: the session stops, the new tag is checked out BESIDE the old
tree, and the session starts from there. Not a checkout in place, because that changes the files
under every process still running from them and leaves no old tree to step back to. The new tree
has to find what the old one wrote — the carry-over above all — so the operator's state lives
apart from the code, in one **data home** that the environment variable `FINIEX_DATA_HOME`
names: the workspace (`user_configs/`), the strategy directories and every store the session
writes. The code tree keeps what a tag carries: `configs/`, `docs/`, the code. Unset, the working
directory is the home, as on a development machine. A named home that does not exist refuses
the start; it is never created on the fly. See
[Data Storage Layout](../architecture/data_storage_layout.md) for which store lives where.

**A session trading real money proves it continued, or refuses.** Before its first order it names
the data home and the carry-over it read — the run that wrote it and when. A session that finds
no carry-over it can use — none, an unreadable one, one in another format, or another profile's —
refuses to start with exit 2: that is a start in the wrong home caught before it trades blind
beside a holding the venue still has. The bot's very first real-money start is declared,
`--first-start`, and the run header records the declaration; a declared first start that finds
a carry-over it could use refuses too, so a flag left behind in a unit cannot switch the rule
off. A dry run and a mock session still start fresh on an empty carry-over: they claim nothing
about the venue.

```
1  systemctl stop <unit>          SIGTERM → normal shutdown: carry-over and ledger row written, exit 0
2  run_index_cli.py status        the stopped session completed — run with FINIEX_DATA_HOME set
3  git checkout of the new tag beside the old tree (a clone or a worktree), its requirements
   installed in an environment of its own — a checkout, never an export: a tree git cannot
   read counts as uncommitted, and real orders refuse to start from it; a shallow clone takes
   --depth N+1, N the commits since the old tag, counted where the history lies
4  the unit points at the new tree; the home and the profile path stay
     WorkingDirectory=/srv/finiex/releases/v1.5.1
     Environment=PYTHONPATH=/srv/finiex/releases/v1.5.1:/srv/finiex/home
     Environment=FINIEX_DATA_HOME=/srv/finiex/home
5  systemctl start <unit>         the boot names the home and the carry-over it continued
6  GET /api/v1/reports/runs       the new tag's commit, the same installation, the same deployment
```

**A shallow clone has to reach the commit it replaces.** The deployment history says how far the
code moved from where the older session's commit stands in the commits the newer session recorded,
and a shallow clone records only what it holds. A full clone or a worktree holds everything; a
shallow clone takes `--depth N+1`, with N counted on a machine that holds the history:

```
git rev-list --count --first-parent v1.5.0..v1.5.1        on the machine with the history: 3
git clone --depth 4 --branch v1.5.1 <url> /srv/finiex/releases/v1.5.1
```

At `--depth 1` the line still shows both hashes and the message, with `+?` for the distance. Going
back to the old tree reads `back N` from the same list. Never count on the shallow clone itself:
measured 2026-10-30 on a throwaway repository, a clone that re-fetched itself with `--depth 1`
answers 1 with exit 0 where the truth is 3, which is why the history never asks git for that count.
The same holds for your strategy's repository.

The code is imported from `PYTHONPATH`, not from the working directory: left on the old tree, the
new command runs the old code, and step 6 shows the old commit. The home stands there as well because
strategy files that import each other (`from user_algos.my_bot.my_math import ...`) find their package
there; without it the session fails with `No module named 'user_algos'`. The API server's unit moves to
the new tree in the same step and names the same home, so a store's reader and its writer never
run two versions. Going back is the same steps with the old tree. The stop must finish inside
systemd's stop timeout (`TimeoutStopSec`, 90 s by default); a kill after that costs the session
its ledger row, never its carry-over.

**Measured on the same session (November 2026): a stop and a start 15 minutes apart.** The stop
ended the session with exit 0 within 1.3 s of the signal, its booking period sealed and its
carry-over written. The started session named the carry-over it continued (the run that wrote it,
and when) and took its first decision 11 s after the start. Each start added about 2.4 KB to
`logs/global.log`, all of it at boot.

## A restart under a changed configuration

A whole week of it, change by change — a rehearsal, an edited parameter, a clean restart, a release,
a flag left behind — is walked through in [Changing a Live Bot](../user_guides/changing_a_live_bot_guide.md).

A restart continues what the last session left at the venue: the cold start takes over this bot's
resting orders and, at spot, its position book. If the configuration changed in between, the new
configuration finishes a trade the old one opened, and the trade's P&L lands in booking periods
that belong to neither (#626). So a session that takes over something still open compares what it
runs with against what the session that left it ran with — both projected onto their composite key
— and refuses to start when the two differ:

```
❌ CONFIGURATION CHANGED WHILE POSITIONS ARE OPEN — start refused

This session continues deployment deploy_20261103_090000_1a2b3c4d (bot my_bot_btcusd).
What the venue still holds was carried over from run 20261104_180012_ab12cd34, and this session's configuration
defines another composite (strategy, conditions changed):

  strategy_config.decision_logic_config.rsi_oversold   40 → 35     strategy     your profile
  safety.max_drawdown_pct                              25 → 12     conditions   your profile
  execution.heartbeat_interval_ms                      500 → 250   conditions   app_config.json as shipped

Still open at the venue:
  · a long position of 0.004 BTC (pos_btcusd_47, this bot's position book)
  · 2 resting order(s) of ours — a sell limit of 0.004 at 71200.0, a sell stop of 0.004 at 66500.0

A trade opened under one configuration and closed under another is the result of neither, so the
start stops.
Ways on:
  …
  3. Accept it for this start — run again with --accept-composite-change 7f3a9c2e. What is open continues under the
     new configuration, and the run records that it crossed. From here the deployment is two series:
     figures that need one long unbroken series — Sharpe, profit factor, the drawdown of one composite,
     a backtest of the same period — start over, or have to be rebuilt piece by piece.
```

Each changed value names the part of the key it feeds and where it comes from now — your profile,
`app_config.json` as shipped or in your workspace, the broker's entry in `market_config.json` as
shipped or in your workspace, a code default no file sets, or a value the start resolves itself
(the account currency, the kind of run). Only the value the session runs with now can be placed:
the files an earlier session read are not kept, only what it ran with. Which values define the
composite is the `session` section of `configs/composite_definition.json`.

### When the flag becomes necessary

Every case is a value that defines the composite, changed while a position or an order was open at
the venue — because a session left it open (positions always stay open at a session's end, resting
orders with `session_end.orders: leave`), or because a session died. It arises in four ways:

1. **The strategy in the profile was edited** — a parameter, a worker, the decision logic.
2. **A condition in the profile was edited** — a safety limit, the order guard, the heartbeat
   interval, the kind of tick source, the session-end policy itself.
3. **A release moved a default the profile does not set.** The profile file is untouched; what the
   session runs with is not. The refusal names the value as `app_config.json as shipped` or as a
   code default. A release that ADDS a setting with a default shows it as `not set → <default>`:
   it exists on one side only, and no file can take it back — when the new value keeps the old
   behaviour, accept the start.
4. **A workspace override changed** — the AutoTrader base layer in the workspace's
   `app_config.json`, or the broker's entry in its `market_config.json` (market type, price
   formation, server clock).

Not cases:

- **A rehearsal followed by real money, as such.** A dry run holds nothing at the venue, and its
  readings never reach real money (below). What a rehearsal tried is not exempt, though: the start
  compares with the configuration real money last ran under, so rehearsing a change while a real
  position is open still needs one of the ways below when real money continues it.
- **A changed composite definition alone.** Both sides are projected under the definition the start
  runs with, so a new tier for a value is no change of what ran.
- **A neutral value** — display, alerts, monitoring, the data window.
- **A clean restart.** With nothing of this bot open, the start goes ahead, says in its log what
  changed, and begins a new stretch of the deployment.
- **A declared continuation** (`carry_over_from`) taking over its partner's book. A study's stages
  change their configuration on purpose; the session log says the comparison was skipped.

### Three ways on

1. **Undo the change** — restore the values; for a shipped or a code default, write the old value
   into the profile. The session continues as one series. A value marked `not set` cannot be
   restored in a file (case 3).
2. **Finish under the old configuration** — run it until nothing is open, then switch. Resting
   orders alone can be cancelled at the venue. A holding sold by hand ends its note only with
   `--book-closed-externally` (*After a holding was sold by hand*, below).
3. **Accept it for this start** — `--accept-composite-change <key>`, with the key the refusal
   printed. What is open continues under the new configuration. The run header records the key
   (`origin.accept_composite_change`), the session's warnings carry `composite_change_accepted` with
   the changed values, and the carry-over is written under the new configuration, so the next
   restart needs nothing.

**The flag names the one composite it accepts.** The key is the first eight characters of the
composite the start runs, as the refusal prints it (more characters work too). A start given
another key is refused again, and the refusal says the configuration changed since the key was
printed. Left in a service unit, the flag keeps naming that one composite, so it never accepts a
later change — that one is refused like the first, and the chain goes on only after a person has
looked at it. Given where nothing changed or nothing is open, the flag is ignored with a note, and
the header still records what was typed. A mock session and a dry run are never checked: they
hold nothing at the venue.

### What a change costs beyond the trade

The refusal is about the trade that crosses the change, but the change costs more than that, and
it costs it whether or not anything was open — a clean restart under a new composite is only
spared the refusal:

- **The record becomes two series.** Every figure measured over one composite starts over at the
  change: its profit factor, its drawdown, and above all its Sharpe ratio, whose reliability grows
  with the length of the unbroken series behind it. A month of one configuration and a month of
  another are two short track records, not one long one.
- **The parity proof becomes several.** A backtest over the same period has to reproduce each
  stretch with the configuration it ran — possible, because what each session ran with is frozen,
  but every change adds a comparison, and the divergence is read stretch by stretch.
- **The continuous test period is broken.** Whatever needed the whole period unbroken — a
  thirty-day run, a year of live statistics — begins again at the change.

So the question before a change is not only "is the new value better" but "is it worth starting
the series again". When it is, accepting it is a decision the record keeps. What four such changes
cost in one week: [Changing a Live Bot](../user_guides/changing_a_live_bot_guide.md), *What the
week cost*.

### What cannot be compared

A carry-over written before the check existed records no configuration; a session whose own
configuration could not be rendered, or whose predecessor's record the run-config store no longer
holds, has nothing to compare either. The start goes ahead — a store that cannot answer must not
lock a bot out of its own position — and its log says so; when something was open, its warnings
carry `carried_configuration_not_compared`. At margin, open positions are read from the venue once
#209 builds that read; until then the check sees our resting orders only.

### The readings follow the kind of run

The carry-over also hands on the account's readings — the drawdown curve and the risk baseline every
limit measures against. A session continues them only when a session of its own kind wrote them,
and a rehearsal never writes over what real money wrote:

| Before → now | Continued | Written by this session |
|---|---|---|
| a rehearsal → a rehearsal | yes — the mechanism stays rehearsable | yes |
| a rehearsal → real money | no, fresh | yes |
| real money → real money | yes | yes |
| real money → a rehearsal | no, fresh | no — real money's stay for its next session |
| real money → a rehearsal → real money | yes, the first session's | yes |
| `--new-deployment` | no, fresh | yes |
| a carry-over from before this was recorded | no, fresh | yes |

A rehearsal's account is simulated. Continued by real money, a simulated peak above the real account
would block entries from the first tick — past a hard limit, flatten real positions over a decline
real money never had — and a simulated denominator below it would loosen every limit. A session
that starts fresh says why at its start and in its warnings (`carried_readings_not_continued`); a
new deployment the operator asked for is only said.

## The disk under the records

A session that cannot record would trade without a record, and a disk that fills during a thirty-day
run stops every record at once — without a warning, the first sign is the first failed write (#632).

**Before the first order**, the start writes a probe of one page into every root the session records
into — the run store, the ledger, the frozen configurations and patches, the logs, the activity list,
the broker cache and both carry-overs — and removes it again. A permission bit is not enough: it
answers yes to root on a read-only folder and says nothing of a network mount or a quota, and an empty
file would pass a block quota that refuses data. And every filesystem
those roots live on needs `storage.min_free_gb_to_start` free, measured as a process that is not root
may use it: the last 5 to 10 % of a filesystem is reserved for root, and a session running as root
would write into it until the very last byte. Either failing ends the start as STARTUP FAILED, with an
alert and exit 2, which a supervisor does not restart; every store and filesystem that fails is named in
the one refusal:

```
❌ STARTUP FAILED — This session cannot record its trading: the disk under /srv/finiex/runtime/cold_start_state
   (the cold_start_state, global_log, run_configs, run_ledger, runs store(s)) has 0.6 GB free, below
   autotrader.storage.min_free_gb_to_start (1 GB) — the session's records would stop when it is full.
   Free the disk or fix the store, then start again.
```

**While the session runs**, a timer of its timeline reads the free space every
`storage.check_interval_s`. Below `storage.warn_free_gb` the operator hears it once per filesystem —
*Disk low*, naming a folder on that disk and its stores — and once more, *Disk recovered*, when the
space has stayed above the floor for the alerts' all-clear period. The same figures are on the
machine view the API serves (`/machine-resources`, `disks`).

**The money record** — the order events and the trades, which the session's money figures and the
parity proof rest on — is forced to the disk every `storage.stream_sync_interval_s` when lines were
written since, so a stop of the machine loses at most that much of it. When one of its streams cannot
be written, its lines wait in memory in their order and the session holds its entries: it manages and
closes its position and opens nothing it could not record. At the same cadence the kept lines are
written again, after the file is cut back to its last forced line — a line half on the disk lies past
it — and the hold lifts the moment they are on the disk:

```
❌ The order_events stream …/order_events.jsonl could not be written at seq 412: [Errno 28] No space
   left on device. Entries are held until it is written again; its lines are kept in memory and
   written again, and the session continues.
✅ Entries lifted: the money record is written again — the 37 line(s) it kept in memory are on the disk.
```

A failed force counts the lines written since the last good one as lost and writes them again with
the rest, because forcing again can answer success over what the system already dropped. The other
streams — the state frames, the tick record, the diagnostics rows — stop at their first failure and
say so once, as before. A session that ends with lines it still could not write says how many are
lost.

## A fill the book does not hold

A session stopped between sending an order and its fill — killed, crashed, or a stop whose wait ran out
— leaves the coins at the venue and nothing in its book. The supervisor starts the next session, and
before it would have bought again: it read only the venue's open orders, and a filled order is closed.

So a start on a real venue, at spot, reads the venue's closed orders since its carry-over was last
written — the *boot read* — and files every fill of its own against the book that carry-over holds:

```
🧬 Cold start: the venue's closed orders read from 2026-12-03 23:59:53 UTC — 1 fill(s) of ours, 1 the book does not hold
❌ Entries held: the venue filled 1 order(s) of ours that the book written at 2026-12-03 23:59:58 UTC does
   not hold: BUY 0.001 BTCUSD (order OQX3…, closed 2026-12-03 23:59:59 UTC, unbooked_entry: it opens a
   position the book does not hold). The session manages and closes what is its own and opens nothing new.
```

The carry-over is written after every change of the book, and it keeps the orders open at each write,
so the read reaches back to the oldest of them: an order whose answer had not arrived, or a resting
order the poll had not read yet, can have filled just before the write. A margin of a few seconds
around the write (`autotrader.cold_start.boot_read_skew_s`) absorbs the difference between our clock
and the venue's; a fill inside it that nothing else explains is filed *unclear*, and holds like an
unbooked one. So does a read that could not finish, and so does a market order of its own the venue
still works at the start (*in flight*): its fill may come yet. Whatever the start cannot account for,
it never buys a second time.

### A buy the start can prove is booked

The commonest such fill has nothing unclear about it: a resting limit buy of the bot's own filled while
no session ran. The venue's closed-order record names it by the bot's key, with the executed volume,
the average price, the fee and the close instant — the very fields a live fill is booked from. So the
start books it as the position the stopped session would have written down, under the id that session
minted, and holds nothing over it:

```
🧬 Cold start: 1 entry(ies) booked from the venue's execution — a fill of the stopped session, at the
   venue's price and fee; the account's balances already hold it, so none is moved:
   pos_btcusd_48  LONG 0.0012 BTCUSD @ 91204.1 (fee 0.27 USD, closed 2026-12-03 23:59:59 UTC, limit p3f9a1c_48)
```

It books a fill only where nothing else is in doubt, and holds otherwise, naming why on the fill:
- a **buy**, filled whole, with its price, fee and close instant reported — a sell at spot could close
  part of a restored long or open against one, and nothing on the wire says which;
- the read complete, and no earlier hold of this kind standing (its read reaches back before the
  book's write);
- the order not also listed open at the venue — a fill between the start's two reads would otherwise
  be booked twice;
- no sell of its own on the instrument in the same read or still open at the venue — it may be this
  buy's close — and no smaller restored short the buy may partly have closed;
- the account unmoved between the balance read that seeded the session and the start's own — the seed
  then already holds the fill, so the position moves no balance.

The fee is not counted in the new session's fees: its account was seeded after the fee was paid. The
position carries it, and so does the trade when the position closes. The booked fill keeps its class
in the cold-start record (`unbooked_entry`, what the read found) and names the position it became
(`booked_position_id`, what the start did). A close of its own the read finds, and a sale by another
owner, are not booked yet — they hold.

### What still holds

A fill the start could not book holds its entries (`unbooked_fill`): the session manages and closes
what is its own, cancels its resting entries, and opens nothing new. The hold does not lift by itself,
and a restart does not lift it either — the next start measures against the same write and finds the
same fill. To end it:

1. Read the fill in the start's cold-start record and in the venue's own order history.
2. Reconcile the account by hand — the coins are there, the book does not know them.
3. Start once with `--attended` and answer yes when the start asks to lift the hold.

A dry run reads nothing at the venue, and a margin session does not read: its positions come back
from the venue itself.

## After a holding was sold by hand

The bot is down, the price moves, and the operator sells the holding at the venue's website. At spot
the bot's position is its own note in the carry-over, not something the venue knows, so nothing ends
that note: every following start finds the book claiming coins the account no longer holds, logs an
ERROR (the session ends with exit 3), and restores the note. The strategy then believes it still
holds the position, and a restart under a changed configuration stays refused because the note
counts as open.

**Start once with `--book-closed-externally <position_id>`**, the id the ERROR names (repeat it for
several notes):

```
❌ Cold start: the restored book's LONG positions claim 0.004 BTC but the account holds 0.0 — 0.004 short.
   … If its holding was sold outside this bot, start once with --book-closed-externally and the note:
   pos_btcusd_7
```

The start honours it only where the venue confirms it: the account must no longer hold the coins the
named notes claim, or they are restored as they are and a warning says so. A confirmed note never
reaches the strategy; it is booked at the session's first instant as a trade with
`close_reason: closed_externally`:

- **at its entry price, with `exit_observed: false`** — the bot never saw the sale, so its gross P&L
  is zero by construction and its fees are the entry's. The sale's real price and fee stand in no
  record of the bot; the trade's P&L therefore differs from the account's change by the result of
  that sale. Pricing it at the market of the moment of the start, possibly days later, would invent a
  result nobody realised.
- **without moving a balance** — the session read its balances from the venue, which already shows
  the sale.

The run header records the ids as typed (`origin.book_closed_externally`), and the session's warnings
carry `book_closed_externally`. The next start, without the flag, finds a covered book and is clean.
Left in a service unit the flag closes nothing later, because position ids never come back. A dry run
and a margin session ignore it: the first restores no notes, the second reads its positions from the
venue.

The established systems decide this from the venue's evidence where they have it — a closing order
the venue reports — and the bot will too once it reads the venue's closed orders at the start (#652).
Until then the operator's word is the only evidence, so the bot never decides it alone.

## What the venue could do, and why it does not here

Kraken offers the mirror of the ping: a dead man's timer that cancels the account's orders when
the client stops refreshing it. It is not armed; see
[What a Venue Holds](../architecture/venue_order_features.md), *The venue's dead man's timer*.

## Related

- [AutoTrader Configuration](autotrader_configuration.md) — the `operator_alerts` and `shutdown` blocks
- [Session End](../architecture/session_end_policy.md) — what a stop does with the orders it still has
- [Credentials Layout](../architecture/credentials_layout.md) — the `services/` directory
- [External Connection Policy](../architecture/external_connection_policy.md) — the alert
  channel's ladder and the ping's cadence
- [Operator Alerts Tests](../tests/autotrader/operator_alerts_tests.md) — the suite
- [Session Stop Tests](../tests/autotrader/session_stop_tests.md) — the settings, the budget and the
  status of a stop

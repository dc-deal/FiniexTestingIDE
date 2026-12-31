# Credentials Layout — Two Directions in One Folder

**Two kinds of secret live in `configs/credentials/`, and they have opposite handling rules.**
One is the tokens this application mints for other people, together with the accounts those tokens
act for; the other is plaintext that other people minted for this application. Treating them alike
is the mistake the folder invites, because nothing about a flat list of `*.json` says which is
which.

This document is the map. It does **not** explain how the HTTP API authenticates a request — that
is [`api_server_architecture.md`](api_server_architecture.md) — and it does not cover the
connection policy for reaching a peer, which is
[`external_connection_policy.md`](external_connection_policy.md).

---

## Which file is which

| File | Direction | Who mints it | What a loss costs | What disclosure costs |
|---|---|---|---|---|
| `consumer_tokens.json` | **inbound** — who may call us | we do | a consumer is locked out | a third party calls our API as that consumer, within its grants |
| `accounts.json` | **inbound** — on whose behalf a token acts | the operator, from a CLI block | every live token refuses the boot | names the people and services that hold access — no credential |
| `rag_credentials*.json` | **outbound** — a sibling project: its signal stream and, for the import, its signal packages (`configs/sentiment_config.json` → `packages`, from the active producer endpoint) | they do | we cannot read their data, nor fetch or acknowledge a package | a third party reads as us, and could acknowledge a package |
| `collector_credentials*.json` | **outbound** — a sibling project: its status routes and, for the import, its tick packages (`configs/data_collector_config.json`) | they do | we cannot read their archive, nor fetch or acknowledge a package | a third party reads as us, and could acknowledge a package it never imported |
| `kraken_credentials.json` | **outbound** — a trading venue | the venue | no live trading | **a third party can move money** |
| `kraken_ledger_credentials.json` | **outbound** — a trading venue, read only | the venue, with no right but to query the ledger and the closed orders and trades | the divergence report cannot read the account's movements | a third party reads the account's history; it cannot trade or withdraw |

Every file exists twice: a **tracked** copy under `configs/credentials/` whose secrets are empty
or switched off, and a **real** one under `user_configs/credentials/`, which is gitignored in
full. The tracked copy is the schema and the example; it is never the credential.

**No run record copies a credential.** A run from a dirty tree keeps its uncommitted code as a
patch — in `run_patches/`, or inside a strategy's own repository (#551) — and a real key pasted
into a tracked placeholder is exactly such a change.
So every changed path under a directory named `credentials` is left out of that patch, at any
depth and in any repository; the run header names the path in `patch_excluded`, and its diff hash
records only that the file changed, never its content. Without this the key would be copied into
the patch store at every run start — before the credential guard below ever sees it — and stay
there after the tracked copy was reverted, because that store deletes nothing. The store itself:
[`data_storage_layout.md` §Run patches](data_storage_layout.md#run-patches-keep-the-code-a-dirty-tree-ran-551).

**The token file holds the PLAINTEXT tokens.** Only the API's in-memory registry reduces them to
SHA-256 digests, so a leaked `consumer_tokens.json` is a leaked credential. It was documented as
digests-only until 2026-09-24. The entry `mint` asks the operator to paste carries the token it
just printed, and the registry digests whatever the file holds — a digest written there would
never match a presented token.

## Tokens and accounts — a client and the one it acts for

A token identifies a **client**: which program is calling. An account identifies on whose
**behalf**: a person, or a machine consumer such as a sibling service (`kind: person | service`).
Every token names exactly one account (`"account": "<id>"`), and the boot refuses a live token
whose account is missing, unknown or switched off. The two files sit side by side because they are
maintained and revoked together.

```
consumer_tokens.json   viewer    who is CALLING      → "account": "analyst"
accounts.json          analyst   on whose BEHALF     kind person · display_name · active · note · profile_picture
```

- An account id follows the same shape as a bot id — up to ten characters of `a-z`, `0-9` and
  hyphen — through one shared predicate. `operator` is **reserved**: the console operator is a
  principal of its own and can never be an account a token acts for.
- The accounts file is not a store: the operator writes it from the block
  `api_token_cli.py account` prints, and the app only reads it. The tracked placeholder holds none.
- Under config isolation (`FINIEX_CONFIG_ISOLATION`, set by the test suite) only the tracked copies
  of these two files answer, so a test run never reads the real tokens.

## Why the inbound file is not named after its protocol

It was called `api_tokens.json`, which says what protocol it serves and nothing about which way it
points. Renamed 2026-09-15 to `consumer_tokens.json` — the same word the code uses (`ConsumerToken`,
and the boot line that reports how many consumers are configured). A name travels with a file; a
folder only orders today's contents.

## The pairing: an address never travels alone

An outbound service's **address lives in the same block as the credential it belongs to**, with a
named environment and one switch that selects it. `sentiment_config.json::producer` is the shape:

```json
"producer": {
  "active": "dev",
  "endpoints": {
    "dev":        { "base_url": "http://host.docker.internal:8100",
                    "credentials_file": "rag_credentials_dev.json" },
    "production": { "base_url": "",
                    "credentials_file": "rag_credentials.json" }
  }
}
```

The pairing is what prevents the failure, not what documents it. A base URL stored apart from its
credential is how a development token reaches a production endpoint — and where the two
environments carry different grants, that arrives as a puzzling 403 on a route the caller believed
was allowed, rather than as an authentication error anyone would recognise.

The tracked file carries the development address, which is harmless, and leaves the production
address **empty**; the real one lives in `user_configs/`.

One exception, because the address is a public API: the Telegram block carries the production
`base_url` (`https://api.telegram.org`) in the tracked file and no development endpoint. That
address is the same for every bot of every user, so it names nothing private and grants nothing;
which bot speaks into which chat is decided by the credential alone. A test bot gets an endpoint
of its own — `dev`, naming another credentials file — rather than another address.

## The directories

```
configs/credentials/
  inbound/   consumer_tokens.json, accounts.json       who may call us, and for whom
  peers/     rag_*, collector_*                        sibling projects, read-only
  venues/    kraken_credentials.json                   real money
             kraken_ledger_credentials.json            read only: the account's ledger, its closed
                                                       orders and trades — a key of its own, so it
                                                       never shares a running bot's nonce
  services/  telegram_*, liveness_<bot_id>.json        outside services we call: the operator
                                                       alert channel and the liveness monitor,
                                                       one ping URL per bot
```

`services/` arrived on 2026-10-13 with the operator alerts (#235). A messenger and a monitoring
service are neither a venue nor a sibling project, so they got a directory of their own rather
than a stretched meaning of `peers/`. Its files are secrets like the others: the bot token can post
as the bot, and the ping URL can fake a liveness ping.

Split on 2026-09-15, when the peer credentials reached four files. The pressure was recent: the
folder held a single file from March to August 2026, and four more arrived in the three weeks
before the split, each of them as "just one more file". That is how a flat namespace stops being
readable — not through one wrong decision, but through several right ones in a row.

A reader resolves a credential by joining a directory with a **relative path**, so the subdirectory
travels in the configured name (`peers/rag_credentials.json`) and the cascade
`user_configs/credentials/` → `configs/credentials/` needs no change. The cascade itself lives in
one place, `python/configuration/credentials_cascade.py`: the venue adapter, its config fetcher,
the producer client and the alert channel all ask there, so an adapter moved into a package of its
own (#328) carries no copy of the rule. The inbound files add config isolation on top of it.

**One thing the split nearly broke, recorded because it would have failed silently.** The guard that
refuses a real credential read from the tracked copy tested the *immediate* parent directory. Under
`configs/credentials/venues/…` that parent is `venues`, the test turned false, and the guard would
have stopped guarding — on the one file that can move money. It now matches `configs/credentials`
at any depth. A safety check that is keyed to a layout has to be re-read when the layout moves.

The API token loader carried its own copy of that check, and the copy was not re-read: until
2026-09-24 it still tested the immediate parent, so a live token in the tracked
`inbound/consumer_tokens.json` did NOT refuse the boot. Both now ask one predicate,
`credential_guard.is_tracked_credential`.

## Adding a peer

1. Ask the peer to mint a token per environment. Their live and development consumers usually carry
   **different grants**; keep them in separate files rather than one file with two values.
2. Write the real secrets to `user_configs/credentials/<peer>_credentials.json` and
   `<peer>_credentials_dev.json`. Never to the tracked copy.
3. Add an empty-valued placeholder of each to `configs/credentials/`, so the schema is visible to
   someone who has no secrets at all.
4. Give the peer its own config file with an `active` switch and an `endpoints` block pairing each
   `base_url` with its `credentials_file` — one file per peer, beside that peer's own timeouts and
   connection policy.

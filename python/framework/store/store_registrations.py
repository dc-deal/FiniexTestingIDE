"""
Store registrations (#486) — every data store, declared once.

This module is DATA, not machinery: it names every place the application persists bytes, and
what kind of place it is. A store that is not declared here has no read path — which is the
whole point, and the reason CLAUDE.md §44 makes an entry here part of adding a store.

Roots are resolved from the config managers on every call rather than frozen at import.
`FINIEX_CONFIG_ISOLATION` points a test run at a different tree, and a module-level constant
would happily report the operator's real one.
"""

from pathlib import Path
from typing import Dict

from python.configuration.app_config_manager import AppConfigManager
from python.configuration.autotrader.kraken_config_fetcher import RUNTIME_CACHE_BASE
from python.configuration.data_home import resolve_in_data_home, workspace_path
from python.configuration.import_config_manager import ImportConfigManager
from python.data_management.index.bars_index_manager import BarsIndexManager
from python.data_management.index.signal_index_manager import SignalIndexManager
from python.data_management.index.tick_index_manager import TickIndexManager
from python.framework.behaviour_comparison.behaviour_checkpoint_store import (
    BEHAVIOUR_CHECKPOINT_FILE,
)
from python.framework.config_directory.config_directory import declared_run_purposes
from python.framework.config_directory.config_directory_index import (
    CONFIG_DIRECTORY_INDEX_FILE,
    ConfigDirectoryIndex,
)
from python.framework.constants.divergence_report_constants import DIVERGENCE_REPORT_FILE
from python.framework.constants.run_layout_constants import (
    GLOBAL_LOG_FILE,
    IMPORT_LOG_SUBDIR,
)
from python.framework.constants.golden_sample_constants import (
    GOLDEN_SAMPLE_HEADER_FILE,
    GOLDEN_SAMPLES_DIR,
)
from python.framework.discoveries.discovery_cache_index import (
    DISCOVERY_INDEX_FILE,
    DiscoveryCacheIndex,
)
from python.framework.fixture_catalog.fixture_production_store import PRODUCTION_RECORD_FILE
from python.framework.persistence.cold_start_state_index import (
    COLD_START_INDEX_FILE,
    ColdStartStateIndex,
)
from python.framework.reporting.certificates.certificate_index import (
    CERTIFICATE_INDEX_FILE,
    CertificateIndex,
)
from python.framework.reporting.store.divergence_report_store import divergence_root
from python.framework.reporting.store.run_index import RunIndex
from python.framework.reporting.store.run_ledger_index import (
    LEDGER_INDEX_FILE,
    RunLedgerIndex,
)
from python.framework.reporting.store.run_results_ledger import LEDGER_COLUMNS
from python.framework.store.entry_members.divergence_entry_members import (
    DIVERGENCE_ENTRY_MEMBERS,
)
from python.framework.store.entry_members.run_entry_members import (
    RUN_ENTRY_MEMBERS,
    run_member_path,
)
from python.framework.store.entry_members.sweep_entry_members import (
    SWEEP_ENTRY_MEMBERS,
    SWEEP_ENTRY_MEMBERS_BY_ID,
)
from python.framework.store.run_config_index import RUN_CONFIG_INDEX_FILE, RunConfigIndex
from python.framework.store.run_config_store import registered_configuration_names
from python.framework.store.run_patch_store import PATCH_SUFFIX
from python.framework.store.store_descriptor import StoreDescriptor
from python.framework.types.activity_registry_types import ACTIVITY_ID_PREFIX
from python.framework.types.config_types.host_identity_config_types import HOST_IDENTITY_FILE_NAME
from python.framework.types.store_member_types import RunEntryMemberId, SweepEntryMemberId
from python.framework.types.store_types import (
    DISCOVERY_CACHE_DIRNAME,
    RetrievalForm,
    StoreBackend,
    StoreId,
)
from python.scenario.generator.window_set_serializer import PROFILE_OUTPUT_DIR

# Where the certificate families live. Not configured anywhere and deliberately so: the release
# checklist names these paths, and the certificates are the one store that is committed.
CERTIFICATES_ROOT = Path('tests')
# `**/reports/` and not `*/reports/`: the benchmark family sits one level deeper
# (tests/simulation/benchmark/reports), and a shallower pattern silently drops it.
CERTIFICATE_GLOB = '**/reports/*_report_*.json'


def build_registrations() -> Dict[StoreId, StoreDescriptor]:
    """
    Every registered store, with its root resolved from the current configuration.

    Returns:
        One descriptor per StoreId
    """
    app_config = AppConfigManager()
    file_logging = app_config.get_file_logging_config_object()
    processed = Path(app_config.get_data_processed_path())
    autotrader_defaults = app_config.get_autotrader_defaults()
    state_path = resolve_in_data_home(Path(
        autotrader_defaults.get('state_persistence', {}).get(
            'path', 'data/runtime/session_state')))
    cold_start_path = resolve_in_data_home(Path(
        autotrader_defaults.get('cold_start', {}).get(
            'path', 'data/runtime/cold_start_state')))

    # The run tree's root is the index's parent by construction (#478 put the index at the top of
    # the tree it describes), so it is derived rather than declared a fourth time.
    runs_root = Path(file_logging.run_index).parent
    sweeps_root = Path(file_logging.run_logs.sweeps)
    # A run is found by its header and a sweep by its mount build's log, as their declarations
    # name them
    run_header = run_member_path(RunEntryMemberId.HEADER)
    mount_build_log = SWEEP_ENTRY_MEMBERS_BY_ID[SweepEntryMemberId.MOUNT_BUILD_LOG].path_for()
    ledger_root = Path(app_config.get_run_ledger_path())
    run_configs_root = Path(app_config.get_run_configs_path())
    run_patches_root = Path(app_config.get_run_patches_path())
    config_directory_root = Path(app_config.get_config_directory_path())
    discovery_root = processed / DISCOVERY_CACHE_DIRNAME

    return {
        StoreId.RUNS: StoreDescriptor(
            store_id=StoreId.RUNS,
            purpose='one folder per run: header, logs, report artifacts',
            doc='docs/architecture/batch_data_flow.md#where-a-runs-logs-land--three-categories-one-source',
            root=runs_root,
            key='run_id',
            form=RetrievalForm.DOCUMENT,
            backend=StoreBackend.DISK,
            entry_glob=f'**/{run_header}',
            index_path=Path(file_logging.run_index),
            index_factory=lambda: RunIndex(file_logging.run_index, file_logging.run_logs,
                                           declared_purposes=declared_run_purposes,
                                           registered_names=registered_configuration_names),
            entry_members=RUN_ENTRY_MEMBERS,
        ),
        StoreId.SWEEPS: StoreDescriptor(
            store_id=StoreId.SWEEPS,
            purpose='one folder per sweep: its data load and ranking',
            doc='docs/architecture/parameter_optimization_system.md#what-a-sweep-directory-holds',
            root=sweeps_root,
            key='sweep_id',
            form=RetrievalForm.DOCUMENT,
            backend=StoreBackend.DISK,
            entry_glob=f'*/{mount_build_log}',
            entry_members=SWEEP_ENTRY_MEMBERS,
            contains_entries_of=StoreId.RUNS,
            note='A sweep keeps no index of its own: the run-results ledger names the sweep on '
                 'every combination\'s rows, so what a sweep is and how its combinations rank '
                 'are read from there, and its ranking file is an export of those rows. The '
                 'combinations are runs, kept in the run store inside the sweep\'s directory. A '
                 'sweep is counted by its mount build\'s log, so one run with mount reuse '
                 'switched off is not counted here; the ledger lists it.',
        ),
        StoreId.DIVERGENCE: StoreDescriptor(
            store_id=StoreId.DIVERGENCE,
            purpose='one folder per live-against-backtest comparison',
            doc='docs/architecture/data_storage_layout.md#a-divergence-comparison-keeps-its-own-record',
            root=divergence_root(),
            key='report_id',
            form=RetrievalForm.DOCUMENT,
            backend=StoreBackend.DISK,
            entry_glob=f'*/{DIVERGENCE_REPORT_FILE}',
            entry_members=DIVERGENCE_ENTRY_MEMBERS,
            note='A comparison keeps no index of its own: it is opened by its report id, and its '
                 'backtests are runs of the run store, named in its report and never copied.',
        ),
        StoreId.RUN_CONFIGS: StoreDescriptor(
            store_id=StoreId.RUN_CONFIGS,
            purpose='the frozen configuration every run started from',
            doc='docs/architecture/data_storage_layout.md#run-configs-are-a-store-and-several-rows-per-file-are-the-point-538',
            root=run_configs_root,
            key='config_id (SHA256 over the normalised content)',
            form=RetrievalForm.DOCUMENT,
            backend=StoreBackend.DISK,
            entry_glob='*/*.json',
            index_path=run_configs_root / RUN_CONFIG_INDEX_FILE,
            index_factory=lambda: RunConfigIndex(run_configs_root),
            note='Every configuration that can START a run — scenario sets and AutoTrader '
                 'profiles alike (#538). A RECORD because it says what a run was configured '
                 'with, and it holds its OWN copy of those bytes rather than pointing at where '
                 'they were found: a source may live in user_algos/, a separate repository '
                 'that is not this store, and an index whose entries live outside its own '
                 'root could not die with its store. SEVERAL rows per source file are the '
                 'normal case here and not a defect — each one is a version, and that is the '
                 'history. Three hashes per entry, because a change means three things: the '
                 'content id says the bytes differ, param_hash what the algo DECIDES, '
                 'scope_hash WHICH DATA runs. Renaming a scenario moves the first and neither '
                 'of the others. Three more kinds have no source file (#547): what a run RAN '
                 "with — a session's rendered profile, a backtest's rendered scenario set, every "
                 'default filled — and the broker configuration it traded with; each is frozen '
                 "from content at the run's start, found by the id the run names, and is a "
                 'record rather than a schema.',
            # The frozen copies carry the content; what was OBSERVED at registration exists
            # only in the index. Correcting that, so the store rejoins `rebuild --all`, is #547.
            rebuild_loses='which file each version came from, when it was first seen, how often '
                          'it ran and its param and scope hashes, so every history empties',
        ),
        StoreId.RUN_PATCHES: StoreDescriptor(
            store_id=StoreId.RUN_PATCHES,
            purpose='the uncommitted code a run from a dirty tree ran',
            doc='docs/architecture/data_storage_layout.md#run-patches-keep-the-code-a-dirty-tree-ran-551',
            root=run_patches_root,
            key="patch_hash (SHA256 over the patch bytes) — not the header's diff_hash, "
                'which digests the changed content',
            form=RetrievalForm.DOCUMENT,
            backend=StoreBackend.DISK,
            entry_glob=f'*{PATCH_SUFFIX}',
            note='The patch of every dirty tree of THIS repository a run ran from (#551): '
                 'tracked changes plus untracked files, so applying it on top of the commit the '
                 'run header names restores the code that ran. Any OTHER repository a strategy '
                 'came from keeps its patches inside itself (.finiex_run_patches/, self-ignoring), '
                 'so private strategy code never enters this tree; those homes are not listed '
                 'here, because a strategy can be loaded from any path and the set of them is '
                 "no configuration. The header's patch_ref resolves against its repository's "
                 'root. Credential homes are left out and named in the '
                 "header's patch_excluded, so no secret is ever copied here. Content-addressed "
                 '— equal patches are one file, and both a write and a read verify the bytes '
                 'against their name. No index: a patch is opened by the file name the run '
                 "header's patch_ref already records, which is not a search. How long a patch "
                 'must outlive the runs naming it is #535; until then nothing here deletes '
                 'anything.',
        ),
        StoreId.RUN_LEDGER: StoreDescriptor(
            store_id=StoreId.RUN_LEDGER,
            purpose='the results table across all runs, one fragment each',
            doc='docs/architecture/parameter_optimization_system.md#the-run-results-ledger-runsledger',
            root=ledger_root,
            key='run_id (a column, never a folder) — a fragment per run; ONE ROW is (run_id, currency, unit_name, period_no), see LEDGER_ROW_KEY',
            form=RetrievalForm.SET,
            backend=StoreBackend.DISK,
            entry_glob='*.parquet',
            index_path=ledger_root / LEDGER_INDEX_FILE,
            index_factory=lambda: RunLedgerIndex(ledger_root, LEDGER_COLUMNS),
            self_healing=True,
        ),
        StoreId.FIXTURE_PRODUCTIONS: StoreDescriptor(
            store_id=StoreId.FIXTURE_PRODUCTIONS,
            purpose='which runs each fixture-catalog production made',
            doc='docs/architecture/fixture_catalog.md#the-production-record',
            root=runs_root / PRODUCTION_RECORD_FILE,
            key='entry_id + produced_at — one line per production',
            form=RetrievalForm.SET,
            backend=StoreBackend.DISK,
            note=('One append-only JSONL file at the root of the run tree (#576): read whole, a '
                  'handful of lines per catalog entry, so it needs no index; beside the run index '
                  'because it describes runs in that tree and dies with it. The CURRENT fixture of '
                  'an entry is derived from it — the newest verified production — and is never '
                  'written into a run.'),
        ),
        StoreId.BEHAVIOUR_CHECKPOINTS: StoreDescriptor(
            store_id=StoreId.BEHAVIOUR_CHECKPOINTS,
            purpose='which two code stands were compared before a deploy',
            doc='docs/architecture/data_storage_layout.md#a-checkpoint-keeps-what-a-comparison-found',
            root=runs_root / BEHAVIOUR_CHECKPOINT_FILE,
            key='bot_id + symbol + both stands\' commits — one line per comparison',
            form=RetrievalForm.SET,
            backend=StoreBackend.DISK,
            note=('One append-only JSONL file at the root of the run tree (#641): read whole, a line per '
                  'deploy, so it needs no index. No entry of the divergence store, which is opened by a '
                  'report id. Both stands\' runs are gone when it is written, so nothing derives it '
                  'again: clearing the run tree makes every deploy read as not checked.'),
        ),
        StoreId.CERTIFICATES: StoreDescriptor(
            store_id=StoreId.CERTIFICATES,
            purpose='release-gate certificates: benchmark, live, feeds',
            doc='docs/architecture/release_certificates.md',
            root=CERTIFICATES_ROOT,
            key='family + release version + date',
            form=RetrievalForm.DOCUMENT,
            backend=StoreBackend.DISK,
            entry_glob=CERTIFICATE_GLOB,
            index_path=CERTIFICATES_ROOT / CERTIFICATE_INDEX_FILE,
            index_factory=lambda: CertificateIndex(CERTIFICATES_ROOT),
        ),
        StoreId.GOLDEN_SAMPLES: StoreDescriptor(
            store_id=StoreId.GOLDEN_SAMPLES,
            purpose='the frozen aggregates of fixture productions',
            doc='docs/architecture/fixture_catalog.md#golden-samples--a-productions-aggregates-frozen',
            root=GOLDEN_SAMPLES_DIR,
            key='entry_id — one folder per fixture-catalog entry',
            form=RetrievalForm.DOCUMENT,
            backend=StoreBackend.DISK,
            entry_glob=f'*/{GOLDEN_SAMPLE_HEADER_FILE}',
            note=('One folder per fixture-catalog entry (#557): the report sections, ledger rows, '
                  'run index rows and read-time views of its newest verified production, frozen so '
                  'that every checkout checks today\'s aggregates against them. Opened by entry id, '
                  'so it needs no index. Committed in the code tree like the certificates and never '
                  'under the data home: it has to outlive the runs it was frozen from, which the run '
                  'tree prunes and git ignores. A new freeze replaces an entry whole; git keeps the '
                  'earlier ones.'),
        ),
        StoreId.COLD_START_STATE: StoreDescriptor(
            store_id=StoreId.COLD_START_STATE,
            purpose="what the framework carries into a bot's next session",
            doc='docs/architecture/live_execution_architecture.md#cold-start--rebuilding-the-shadow-at-boot-355--493',
            root=cold_start_path,
            key='<bot_id>_<symbol>',
            form=RetrievalForm.DOCUMENT,
            backend=StoreBackend.DISK,
            entry_glob='*.json',
            index_path=cold_start_path / COLD_START_INDEX_FILE,
            index_factory=lambda: ColdStartStateIndex(cold_start_path),
            note='The FRAMEWORK carry-over beside the algo one (#355): the session keys this '
                 'bot sent orders under, the highest position counter it minted, and the open '
                 'position book — at spot a holding is a balance the venue cannot describe as '
                 'a position, so it only survives a restart because we wrote it down. Its own '
                 'store rather than a section in session_state, because that one is gated '
                 'behind the algo opt-in while this must be written for every live bot. It '
                 'HAS an index because something searches ACROSS bots — which bot carries '
                 'what, since when, from which run. Written at boot, at shutdown, and '
                 'whenever the open book changes. History is deliberately absent: a '
                 'carry-over overwrites, so what a given boot adopted lives in that run RECORD '
                 'and the two indexes are joined.',
        ),
        StoreId.SESSION_STATE: StoreDescriptor(
            store_id=StoreId.SESSION_STATE,
            purpose='what an algo carries into its next session (opt-in)',
            doc='docs/user_guides/algo_state_persistence_guide.md',
            root=state_path,
            key='<bot_id>_<symbol>',
            form=RetrievalForm.DOCUMENT,
            backend=StoreBackend.DISK,
            entry_glob='*.json',
            note='No index: a bot opens its own file by key, which is not a search.',
        ),
        StoreId.TICKS: StoreDescriptor(
            store_id=StoreId.TICKS,
            purpose='the imported tick archive, per broker and symbol',
            doc='docs/data_pipeline/data_import_pipeline.md',
            root=processed,
            key='broker / symbol / file',
            form=RetrievalForm.RANGE,
            backend=StoreBackend.DISK,
            entry_glob='*/ticks/**/*.parquet',
            index_path=processed / TickIndexManager.INDEX_FILE_PARQUET,
            note='Index owned by TickIndexManager; converges on the shared base under #583.',
        ),
        StoreId.BARS: StoreDescriptor(
            store_id=StoreId.BARS,
            purpose='bars rendered from the ticks, per timeframe',
            doc='docs/data_pipeline/data_import_pipeline.md#what-the-archive-guarantees-about-a-bar-file',
            root=processed,
            key='broker / symbol / timeframe',
            form=RetrievalForm.RANGE,
            backend=StoreBackend.DISK,
            # The manager scans '*_BARS.parquet' (bars_index_manager.py:94). The catalog must
            # count what the index holds, not a wider set that happens to be identical today.
            entry_glob='*/bars/**/*_BARS.parquet',
            index_path=processed / BarsIndexManager.INDEX_FILE_PARQUET,
            derived_from=(StoreId.TICKS,),
            note=('DERIVED, not archive: rendered from the tick archive, and today only by a full '
                  're-render that replaces each file once its new version is verified, and removes '
                  'files without a source only after every symbol rendered '
                  '(BarImporter.render_bars_for_all_symbols). Every bar file already '
                  'carries its build stamp — importer_version, rendered_at, source_version_min/max '
                  '— and nothing compares it; that check is #583. Index owned by BarsIndexManager.'),
        ),
        StoreId.SIGNALS: StoreDescriptor(
            store_id=StoreId.SIGNALS,
            purpose='the imported sentiment signal archive',
            doc='docs/data_pipeline/signal_data_source.md#identity--layout',
            root=processed / 'signals',
            key='sentiment type / symbol / day',
            form=RetrievalForm.RANGE,
            backend=StoreBackend.DISK,
            # Matches SignalIndexManager's own scan depth — one level per sentiment type.
            entry_glob='*/*.parquet',
            index_path=processed / 'signals' / SignalIndexManager.INDEX_FILE_PARQUET,
            note='Index owned by SignalIndexManager; converges on the shared base under #583.',
        ),
        StoreId.DISCOVERY_CACHES: StoreDescriptor(
            store_id=StoreId.DISCOVERY_CACHES,
            purpose='analyses derived from the archive',
            doc='docs/discovery_system.md#cache-system',
            root=discovery_root,
            key='family / broker_symbol',
            form=RetrievalForm.DOCUMENT,
            backend=StoreBackend.DISK,
            entry_glob='**/*.parquet',
            index_path=discovery_root / DISCOVERY_INDEX_FILE,
            index_factory=lambda: DiscoveryCacheIndex(discovery_root),
            derived_from=(StoreId.BARS, StoreId.TICKS),
        ),
        StoreId.BROKER_RUNTIME: StoreDescriptor(
            store_id=StoreId.BROKER_RUNTIME,
            purpose='broker specifications fetched from the venue',
            doc='docs/broker_config_guide.md#static-seed--hot-cache-model',
            root=resolve_in_data_home(RUNTIME_CACHE_BASE),
            key='broker_type',
            form=RetrievalForm.DOCUMENT,
            backend=StoreBackend.DISK,
            entry_glob='*/*_broker_config.json',
            note=('No index: one file per broker, opened by a known key. `derived_from` stays empty '
                  'on purpose — its source is a remote broker API, which is not a store and cannot '
                  'be named as one. Its own freshness ladder lives in the fetcher (7/30 days).'),
        ),
        StoreId.CONFIG_DIRECTORY: StoreDescriptor(
            store_id=StoreId.CONFIG_DIRECTORY,
            purpose='every configuration that can start a run, cached',
            doc='docs/architecture/data_storage_layout.md#the-config-directory-reads-and-writes-nothing-but-itself-554',
            root=config_directory_root,
            key='path of the configuration file (its path in the project is the served identity)',
            form=RetrievalForm.SET,
            backend=StoreBackend.DISK,
            entry_glob=CONFIG_DIRECTORY_INDEX_FILE,
            index_path=config_directory_root / CONFIG_DIRECTORY_INDEX_FILE,
            index_factory=lambda: ConfigDirectoryIndex(config_directory_root),
            # Its rebuild only deletes the file; the directory's next read re-reads every file and
            # writes it again, and does the same for a file from other logic. Without the flag the
            # catalog answered its own rebuild with "never built — rebuild", which deletes again.
            self_healing=True,
            note=('The directory of every configuration that can start a run (#554): one cached '
                  'reading per scenario set or AutoTrader profile, keyed on its path, mtime and '
                  'size, so a request reads only files that changed. `derived_from` stays empty on '
                  'purpose — its sources are hand-written configuration files, which are not a '
                  'store. Deleting it costs one re-read of every file and loses nothing. A read '
                  'never writes the run-config store.'),
        ),
        StoreId.GENERATOR_PROFILES: StoreDescriptor(
            store_id=StoreId.GENERATOR_PROFILES,
            purpose='generated scenario windows the generator reuses',
            doc='docs/generator/generator_block_splitting_architecture.md',
            root=PROFILE_OUTPUT_DIR,
            # The MINUTE is part of the key, not decoration: the name is
            # `{broker}_{symbol}_profile_{cont|vol}_{YYYYmmdd_HHMM}.json`, so several profiles
            # for one triple coexist by design — regenerating does not replace, it adds. Saying
            # only the triple would describe a store that overwrites itself, which this one does
            # not. `generate-profile --output <name>` replaces the whole mint, and then the file
            # name carries none of this while the document inside still declares it.
            key='mode / broker / symbol / generated_at (minute)',
            form=RetrievalForm.DOCUMENT,
            backend=StoreBackend.DISK,
            entry_glob='*/*/*.json',
            derived_from=(StoreId.DISCOVERY_CACHES,),
            note=('Generated window sets. Each carries `profile_meta.discovery_fingerprints` for '
                  'the cache families the generator reads, and '
                  '`GeneratorProfileLoader.validate_fingerprints` already compares them — the one derived store in this project whose validity rule was '
                  'complete before the model existed. Lives under configs/ and is VERSIONED, which '
                  'is unusual for a DERIVED store; the kind describes its nature, not its tracking.'),
        ),
        StoreId.FINISHED_ARCHIVE: StoreDescriptor(
            store_id=StoreId.FINISHED_ARCHIVE,
            purpose='collector files after import, loose or zipped',
            doc='docs/architecture/data_storage_layout.md#why-the-special-stores-stay-special',
            root=Path(ImportConfigManager().get_data_finished_path()),
            key='zip or file name',
            form=RetrievalForm.DOCUMENT,
            backend=StoreBackend.DISK,
            entry_glob=('**/*.json', '**/*.zip'),
            note=('Where the conveyor ends: the raw collector files the whole archive was imported '
                  'from, moved here unchanged by the import and later zipped by hand — the tick '
                  'files under Archives/, the signal envelopes under Archives/signals/. An entry '
                  'is one zip or one loose file: a loose file is a copy once a zip holds it and '
                  'is then removed, one in no zip yet is a source file. A fetched tick package '
                  'keeps its manifest beside its zip (<zip stem>.manifest.json). A history fetch whose '
                  'parts were removed after its verified import exists only here, as its '
                  'converted files. '
                  'No index — nothing searches it; a zip\'s member list is read without '
                  'extracting it when a file has to be re-examined.'),
        ),
        StoreId.EXTERNAL_HISTORY: StoreDescriptor(
            store_id=StoreId.EXTERNAL_HISTORY,
            purpose="a venue's published history, kept as downloaded",
            doc='docs/architecture/data_storage_layout.md#the-external-history-store',
            root=Path(ImportConfigManager().get_data_external_path()),
            key='vendor / dataset / fetch folder',
            form=RetrievalForm.DOCUMENT,
            backend=StoreBackend.DISK,
            entry_glob='*/*/*/manifest.json',
            note=('The source of truth for data no instance of ours recorded (#561), for as long '
                  'as a fetch is kept: the parts exactly as the vendor publishes them, with a '
                  'manifest keyed on each part\'s SHA-256 and the time it was fetched — a vendor '
                  'may re-upload under the same release label. Never rewritten; no index, a fetch '
                  'is opened by its folder. A fetch\'s parts may be removed once its conversion is '
                  'imported and verified: the converted files then live in the finished archive, '
                  'each naming its parts and their checksums, so the store can be empty while the '
                  'history it held is complete. Stays on this machine and never enters a data '
                  'package.'),
        ),
        StoreId.RAW_INBOX: StoreDescriptor(
            store_id=StoreId.RAW_INBOX,
            purpose='collector files waiting to be imported',
            doc='docs/architecture/data_storage_layout.md#why-the-special-stores-stay-special',
            root=Path(ImportConfigManager().get_data_raw_path()),
            key='file name',
            form=RetrievalForm.NONE,
            backend=StoreBackend.DISK,
            note=('Conveyor, not a store: a file lies here in order to disappear. The importer '
                  'reads it and MOVES it — to the finished archive when the archive took it, to '
                  'the refused files when not — and never rewrites the content; every import '
                  'drains it. A zip\'s files pass through the unpacking directory, one folder '
                  'per zip, which exists only while a zip is unpacked. A tick package the import '
                  'fetches arrives as <zip>.part until its hash is proven, with its manifest '
                  'beside it. A header and an index would make it something it is not.'),
        ),
        StoreId.REFUSED_FILES: StoreDescriptor(
            store_id=StoreId.REFUSED_FILES,
            purpose='collector files the import refused, kept unchanged',
            doc='docs/architecture/data_storage_layout.md#why-the-special-stores-stay-special',
            root=Path(ImportConfigManager().get_data_refused_path()),
            key='file or zip name',
            form=RetrievalForm.NONE,
            backend=StoreBackend.DISK,
            note=('Quarantine, not a store: a raw file or zip the import refused or failed on '
                  'lies here unchanged, with a note of every refusal beside it '
                  '(<name>.refused.txt), until somebody decides — back into the import inbox '
                  'once its cause is fixed. The import only ever adds to it: it is raw source of '
                  'truth, and nothing refused is read again by the next import.'),
        ),
        StoreId.GLOBAL_LOG: StoreDescriptor(
            store_id=StoreId.GLOBAL_LOG,
            purpose='the framework-wide log every process appends to',
            doc='docs/architecture/data_storage_layout.md#why-the-special-stores-stay-special',
            root=Path(file_logging.global_log_dir) / GLOBAL_LOG_FILE,
            key='—',
            form=RetrievalForm.NONE,
            backend=StoreBackend.DISK,
            note=('Append stream without identity. It gets bounding and rotation (#476), '
                  'never an index.'),
        ),
        StoreId.IMPORT_LOGS: StoreDescriptor(
            store_id=StoreId.IMPORT_LOGS,
            purpose='one log file per data import',
            doc='docs/architecture/data_storage_layout.md#an-imports-log-and-its-timings',
            root=Path(file_logging.global_log_dir) / IMPORT_LOG_SUBDIR,
            key='import id (the UTC start plus a random half, e.g. 20261010_090011_a3f9c2d1)',
            form=RetrievalForm.DOCUMENT,
            backend=StoreBackend.DISK,
            entry_glob='import_*.log',
            note=('No index: a file is opened by the import id it is named after, which the '
                  "import's summary prints, and nothing searches across imports yet. No "
                  'lifetime either — a store lifetime is #535.'),
        ),
        StoreId.IMPORT_TIMINGS: StoreDescriptor(
            store_id=StoreId.IMPORT_TIMINGS,
            purpose='measured import step durations, for estimates',
            doc='docs/architecture/data_storage_layout.md#an-imports-log-and-its-timings',
            root=Path(ImportConfigManager().get_import_timings_path()),
            key='—',
            form=RetrievalForm.DOCUMENT,
            backend=StoreBackend.DISK,
            note=("One file, written once after a complete import into the production archive. "
                  "`derived_from` stays empty on purpose — its source is the imports' own "
                  'durations, not a store. Deleting it loses nothing but the next estimate.'),
        ),
        StoreId.HOST_IDENTITY: StoreDescriptor(
            store_id=StoreId.HOST_IDENTITY,
            purpose="this installation's id, named in every run header",
            doc='docs/architecture/run_origin_and_code_identity.md#the-origin--who-started-the-run-for-whom-and-where',
            root=workspace_path(HOST_IDENTITY_FILE_NAME),
            key='—',
            form=RetrievalForm.NONE,
            backend=StoreBackend.DISK,
            note=('The installation\'s minted identity (#551): one file, written once on the first '
                  'start and never rewritten — a broken file refuses the start instead of being '
                  'minted again, and read by its own manager only. SPECIAL, because it is none of '
                  'the other kinds: not a record of '
                  'an event, not carried over by a bot, not an input, and deleting it is not '
                  'harmless — the next start mints a DIFFERENT identity, and every run header '
                  'after it names another host. Workspace, never tracked.'),
        ),
        StoreId.ACTIVITIES: StoreDescriptor(
            store_id=StoreId.ACTIVITIES,
            purpose='what runs on this machine, while it runs',
            doc='docs/architecture/activity_registry.md#how-an-entry-lives-and-dies',
            root=app_config.get_activity_registry_path(),
            key='activity_id',
            form=RetrievalForm.NONE,
            backend=StoreBackend.DISK,
            entry_glob=f'{ACTIVITY_ID_PREFIX}*.json',
            note=("One entry per running activity (#603), held by a kernel lock for its "
                  "activity's life and removed at its end, and read by its own reader only, which "
                  'clears what a killed process left behind. SPECIAL, because it is none of the '
                  'other kinds: nothing in it outlives its activity, so it is no record, no '
                  'carry-over and no input, and it is built from no store. One directory per '
                  'machine, outside every code tree.'),
        ),
    }

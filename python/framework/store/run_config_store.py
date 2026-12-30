"""
FiniexTestingIDE - Run Config Store (#538)

Every configuration that can start a run, with an identity, a home and a history.

Before this store a scenario set and an AutoTrader profile were files at a path, and a path is
not an identity. Three things followed from that one gap. Nothing could say two runs used the
SAME configuration — measured on this tree: 53 per-run config snapshots holding 23 distinct
contents, one of them eight times. A config edited yesterday left no trace that it changed. And
the backtest half of a parity measurement could not name its own strategy identity at all, where
the live half has carried `param_hash` and `profile_hash` since #497.

**The store owns its own bytes.** Registering a config FREEZES it here under its content id
rather than pointing at where it was found. That is not tidiness: a source may live in
`user_algos/`, which is a separate repository, and an index whose entries live outside its own
root could not die with its store (§44).

**It never says where a file lives.** An entry records where a version WAS, one path per name,
and cannot tell that a second file has that name today; `config_name_resolver.py` looks (#674).
"""

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from python.configuration.app_config_manager import AppConfigManager
from python.configuration.cascade.backtest_cascade import BacktestCascade
from python.configuration.config_name_resolver import configuration_name
from python.framework.constants.scenario_set_constants import VARIANT_BASE_CONTENT_KEY
from python.framework.store.run_config_index import (
    FROZEN_SUBDIR,
    RunConfigIndex,
    known_configuration_name,
)
from python.framework.types.run_config_types import (
    RunConfigEntry,
    RunConfigHistory,
    RunConfigKind,
)
from python.framework.types.store_types import StoreId
from python.framework.utils.atomic_file_utils import write_text_atomic
from python.framework.utils.config_check_utils import without_meta_keys
from python.framework.utils.config_fingerprint_utils import generate_config_fingerprint
from python.framework.utils.file_utils import create_directory

# The keys that decide WHICH DATA a scenario runs, as opposed to what the algo decides with it.
# Kept here rather than inferred, because a reader has to know the difference to read a history
# correctly and inference would guess (§49).
_SCOPE_KEYS = ('symbol', 'start_date', 'end_date', 'max_ticks', 'enabled')


class RunConfigStore:
    """
    The registered run configurations, keyed by the content they hold.

    Args:
        root: The `run_configs` directory
    """

    def __init__(self, root: Path):
        self._root = Path(root)
        self._index = RunConfigIndex(self._root)

    def get_index(self) -> RunConfigIndex:
        """
        The store's index.

        Returns:
            The index object, for callers that read rather than register
        """
        return self._index

    def set_index_lock_wait_s(self, wait_s: float) -> None:
        """
        How long this store waits for its index lock before giving up.

        Args:
            wait_s: The bound in seconds; a session hands its short one (#650)
        """
        self._index.set_lock_wait_s(wait_s)

    def register(self, source: Path, kind: RunConfigKind,
                 base: Optional[Path] = None) -> RunConfigEntry:
        """
        Record what a file currently holds, freezing its content if that content is new.

        Idempotent by construction: the id IS the content, so registering an unchanged file twice
        writes no second copy and only moves `last_seen`. A changed file mints a new id and lands
        beside its predecessor, which is what turns the index into a history.

        A variant is registered WITH its base (#674): the base's content is embedded under its own
        key, so one id names the variant and the base together and moves when either changes, and
        the frozen copy holds both. The row's `param_hash` and `scope_hash` are the base's, because
        a variant that runs here changes neither what the algo decides nor which data runs — its
        kind allows it no strategy and no scenarios. The source columns stay the variant file's.

        Args:
            source: The config file as it was found
            kind: Which pipeline it starts
            base: The scenario set a variant file derives from; None for any other file

        Returns:
            The entry for the content this file now holds
        """
        # The freshness stamp is taken BEFORE the content it describes, never after. `sync()`
        # skips a file whose (mtime, size) still match the indexed row, so a file edited between
        # the two reads would be registered under its OLD content id carrying its NEW stamp —
        # and then never read again: the version would be lost from the history, `resolve()`
        # would keep vouching for superseded content, and the config a run actually ran under
        # could no longer be named. Taken first, the stamp errs old, which costs one needless
        # re-read. Same precaution as `run_ledger_index`, which backdates its index to the
        # instant its own source read began.
        stat = source.stat()
        raw = json.loads(source.read_text(encoding='utf-8'))
        # What decides and which data runs: the file itself, or a variant's base
        hashed = raw
        if base is not None:
            hashed = json.loads(base.read_text(encoding='utf-8'))
            raw = {**raw, VARIANT_BASE_CONTENT_KEY: hashed}
        config_id = generate_config_fingerprint(raw)
        now = datetime.now(timezone.utc)

        frozen = self._frozen_path(config_id, kind)
        if not frozen.exists():
            self._freeze(raw, frozen)

        # The id's earlier row and the new one are read and written as one step, so a
        # concurrent registration keeps its first_seen and run_count (#650)
        with self._index.updating():
            known = self._index.by_id(config_id)
            entry = RunConfigEntry(
                config_id=config_id,
                kind=kind,
                frozen_file=frozen.name,
                source_name=source.name,
                source_path=str(source),
                source_mtime=stat.st_mtime,
                source_size=stat.st_size,
                # A content id that is already known keeps the date it was FIRST seen — that date is
                # the one the history reads, and re-registering an unchanged file must not move it.
                first_seen=known.first_seen if known else now,
                last_seen=now,
                param_hash=param_hash_of(hashed),
                scope_hash=_scope_hash(hashed) if kind is RunConfigKind.SCENARIO_SET else None,
                run_count=known.run_count if known else 0,
                configuration_name=configuration_name(source),
            )
            self._index.upsert(entry)
        return entry

    def register_document(self, content: Dict[str, Any], kind: RunConfigKind) -> RunConfigEntry:
        """
        Record a document the run produced rather than read — a rendered profile, a broker
        configuration — freezing it if its content is new.

        Content-addressed like `register`: the same content names the same id and writes no
        second copy. A document that records its own making changes with it — a broker
        configuration carries the instant it was fetched and exported — so a session that fetches
        the venue again at its restart names a new id where nothing it trades with changed. A
        comparison therefore reads such documents by content, never by id. The source columns stay
        EMPTY on purpose: they mean "the file a caller asks for", and a rendered document must
        never answer a lookup by file name — `resolve()` and `history()` would otherwise hand it
        back as the newest version of the profile it was rendered from. It is found by its id,
        which the run's header or its broker section names.

        Args:
            content: The document, JSON-serialisable
            kind: One of the kinds that has no source file

        Returns:
            The entry for this content
        """
        if kind.has_source_file():
            raise ValueError(f'{kind.value} is registered from its file, not from content')
        config_id = generate_config_fingerprint(content)
        now = datetime.now(timezone.utc)

        frozen = self._frozen_path(config_id, kind)
        if not frozen.exists():
            self._freeze(content, frozen)

        # The id's earlier row and the new one are read and written as one step, so a
        # concurrent registration keeps its first_seen and run_count (#650)
        with self._index.updating():
            known = self._index.by_id(config_id)
            entry = RunConfigEntry(
                config_id=config_id,
                kind=kind,
                frozen_file=frozen.name,
                source_name='',
                source_path='',
                source_mtime=0.0,
                source_size=0,
                first_seen=known.first_seen if known else now,
                last_seen=now,
                run_count=known.run_count if known else 0,
            )
            self._index.upsert(entry)
        return entry

    def history(self, source_name: str) -> List[RunConfigHistory]:
        """
        Every version a name stands for, one history per file.

        Apart, because a version is compared with the one before it, and two files called the same
        are not versions of each other.

        Args:
            source_name: A configuration name, or a file name, which several files may share

        Returns:
            The histories, the file registered first on top, each oldest version first; empty when
            the name was never registered
        """
        by_file: Dict[str, List[RunConfigEntry]] = {}
        for entry in self._index.versions_of(source_name):
            file = known_configuration_name(entry) or entry.source_path or entry.source_name
            by_file.setdefault(file, []).append(entry)
        return [RunConfigHistory(source_name=file, versions=versions)
                for file, versions in by_file.items()]

    def frozen_path_of(self, config_id: str) -> Optional[Path]:
        """
        The store's own copy of one registered configuration.

        Args:
            config_id: The content id

        Returns:
            The path to the frozen bytes, or None when the id is unknown
        """
        entry = self._index.by_id(config_id)
        if entry is None:
            return None
        return self._frozen_path(config_id, entry.kind)

    def read_frozen(self, config_id: str, kind: RunConfigKind) -> Dict[str, Any]:
        """
        One frozen document read back by its id, where it is of the kind asked for.

        Args:
            config_id: The content id
            kind: What the document must be

        Returns:
            The document as it was frozen
        """
        entry = self._index.by_id(config_id)
        path = self.frozen_path_of(config_id)
        if entry is None or path is None or not path.exists():
            raise FileNotFoundError(f'The run-config store holds no document {config_id}.')
        if entry.kind is not kind:
            raise ValueError(f'The document {config_id} is a {entry.kind.value} document, not a '
                             f'{kind.value} one.')
        with open(path, 'r', encoding='utf-8') as handle:
            return json.load(handle)

    def note_run(self, config_id: str) -> None:
        """
        Record that a run used this configuration.

        Args:
            config_id: The content id the run named
        """
        # Counted under one hold: two runs that note one configuration at once both count (#650)
        with self._index.updating():
            entry = self._index.by_id(config_id)
            if entry is None:
                return
            entry.run_count += 1
            entry.last_seen = datetime.now(timezone.utc)
            self._index.upsert(entry)

    def _frozen_path(self, config_id: str, kind: RunConfigKind) -> Path:
        """
        Where one content id's copy belongs.

        Args:
            config_id: The content id
            kind: Which pipeline it starts

        Returns:
            The path, whether or not it exists yet
        """
        return self._root / FROZEN_SUBDIR[kind] / f'{config_id}.json'

    @staticmethod
    def _freeze(raw: Dict[str, Any], target: Path) -> None:
        """
        Write the store's own copy, atomically.

        The NORMALISED form is written — sorted keys, one indent — not the source bytes, because
        that is what the id was computed over. A frozen copy whose bytes did not hash back to its
        own file name would be a record that cannot check itself.

        Args:
            raw: The parsed configuration
            target: Where the copy belongs
        """
        create_directory(target.parent, holds='the frozen run configurations')
        write_text_atomic(target, json.dumps(raw, sort_keys=True, indent=1), StoreId.RUN_CONFIGS)


def param_hash_of(raw: Dict[str, Any]) -> str:
    """
    Fingerprint what the algo DECIDES — the same value the ledger carries.

    A scenario set's strategy config may be declared globally, per scenario, or both; the ledger
    already folds that the same way (one hash when every scenario agrees, a hash over the list
    when they do not), and this mirrors it so a config row and a run row are directly comparable.
    A scenario's own block is merged over the global one by the loader's own cascade, so a
    scenario that overrides one parameter is hashed as the strategy it runs — never as the
    fragment it declares (#615). Like the ledger, it covers the scenarios the loader keeps (a
    disabled one runs nothing) and folds their hashes in sorted order, so the order the set lists
    them in moves nothing. A comment is no parameter: the loaders drop it, and so does this.

    Args:
        raw: The parsed configuration

    Returns:
        SHA256 hex digest
    """
    raw = without_meta_keys(raw)
    scenarios = raw.get('scenarios')
    if not isinstance(scenarios, list):
        return generate_config_fingerprint(raw.get('strategy_config') or {})

    base = raw.get('global', {}).get('strategy_config') or raw.get('strategy_config') or {}
    per = sorted(generate_config_fingerprint(
                     BacktestCascade.merge_strategy_config(base, s.get('strategy_config') or {}).values)
                 for s in scenarios if isinstance(s, dict) and s.get('enabled', True))
    if not per:
        return generate_config_fingerprint(base)
    return per[0] if len(set(per)) == 1 else generate_config_fingerprint({'per_scenario': per})


def registered_configuration_names() -> Dict[Tuple[str, str], str]:
    """
    Which file of the project each registered configuration was, for a run recorded before its header
    named the file (#674).

    The store holds one row per CONTENT, naming the file registered last. The file name is therefore
    part of the key: a run finds its file only where that row is of the name the run recorded. Two
    copies of one name and one content cannot be told apart, and the one registered last answers.

    Returns:
        (content id, file name) → configuration name; a file outside the project is absent
    """
    store = RunConfigStore(Path(AppConfigManager().get_run_configs_path()))
    names = {(entry.config_id, entry.source_name): known_configuration_name(entry)
             for entry in store.get_index().entries()}
    return {key: name for key, name in names.items() if name}


def _scope_hash(raw: Dict[str, Any]) -> str:
    """
    Fingerprint WHICH DATA runs — symbols, windows, tick caps, enabled flags.

    The reason this exists beside `param_hash`: a config can change in four ways and they mean
    different things. Adding a scenario changes the scope and not the decisions; raising a
    worker's period changes the decisions and not the scope; renaming a scenario changes NEITHER
    and only the content id moves. Without this second hash the last two cases are
    indistinguishable, and "different file, same meaning" is exactly what a reader of a history
    needs to be told.

    Args:
        raw: The parsed configuration

    Returns:
        SHA256 hex digest over the scoping keys of every scenario, in order
    """
    scenarios = raw.get('scenarios') or []
    scoped: List[Dict[str, Any]] = [
        {k: s.get(k) for k in _SCOPE_KEYS if k in s}
        for s in scenarios if isinstance(s, dict)
    ]
    return generate_config_fingerprint({'scenarios': scoped})

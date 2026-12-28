"""
Run configs as a store (#538).

A configuration that starts a run used to be a file at a path, and a path is not an identity:
nothing could say two runs used the same configuration, an edited file left no trace, and the
backtest half of a parity measurement could not name its own strategy identity at all.

Two properties carry the whole design and this suite is organised around them.

**The identity is the CONTENT.** Registering the same bytes twice is one entry; changing them
mints a second beside the first, and that accumulation IS the history. Normalised rather than
raw, so a reformatted file stays the same configuration.

**Three hashes, because a change means three things.** The content id says the bytes differ,
`param_hash` what the algo DECIDES, `scope_hash` WHICH DATA runs. Only the three together can
say that a renamed scenario changed nothing a run would do — which is the question a reader of a
history actually has.
"""

import json
import time
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from python.configuration.app_config_manager import AppConfigManager
from python.configuration.data_home import DATA_HOME_ENV
from python.framework.constants.scenario_set_constants import VARIANT_BASE_CONTENT_KEY
from python.framework.factory.broker_config_factory import BrokerConfigFactory
from python.framework.store.broker_config_freeze import freeze_broker_config
from python.framework.store import run_config_store as run_config_store_module
from python.framework.store.run_config_store import (
    RunConfigStore,
    registered_configuration_names,
)
from python.framework.types.run_config_types import RunConfigKind
from python.framework.utils.config_fingerprint_utils import to_plain

_BASE = {
    'scenario_set_name': 'demo',
    'global': {'strategy_config': {'workers': {'rsi': {'period': 14}}}},
    'scenarios': [
        {'scenario_name': 'a', 'symbol': 'BTCUSD', 'start_date': '2026-01-01', 'enabled': True},
    ],
}


def _write(path: Path, payload: dict, indent: int = 2) -> Path:
    """
    Write a config and make sure its mtime moves.

    Args:
        path: Where to write
        payload: The configuration
        indent: JSON indentation, so a pure FORMATTING change can be expressed

    Returns:
        The path written
    """
    path.write_text(json.dumps(payload, indent=indent), encoding='utf-8')
    time.sleep(0.01)
    return path


@pytest.fixture
def store(tmp_path) -> RunConfigStore:
    """A store in a throwaway root."""
    return RunConfigStore(tmp_path / 'run_configs')


@pytest.fixture
def source(tmp_path) -> Path:
    """A scenario set file that tests rewrite."""
    sources = tmp_path / 'sources'
    sources.mkdir(parents=True, exist_ok=True)
    return _write(sources / 'my_set.json', _BASE)


class TestTheIdentityIsTheContent:

    def test_the_same_bytes_register_once(self, store, source):
        first = store.register(source, RunConfigKind.SCENARIO_SET)
        second = store.register(source, RunConfigKind.SCENARIO_SET)

        assert first.config_id == second.config_id
        assert len(store.get_index().entries()) == 1
        assert len(store.get_index().frozen_files()) == 1

    def test_reformatting_alone_is_the_same_configuration(self, store, source):
        """
        The id is computed over the NORMALISED content, so indentation is not identity. A raw-byte
        id would fill the history with versions that mean nothing.
        """
        first = store.register(source, RunConfigKind.SCENARIO_SET)
        _write(source, _BASE, indent=8)
        second = store.register(source, RunConfigKind.SCENARIO_SET)

        assert first.config_id == second.config_id

    def test_a_changed_value_mints_a_second_version(self, store, source):
        store.register(source, RunConfigKind.SCENARIO_SET)
        changed = json.loads(json.dumps(_BASE))
        changed['global']['strategy_config']['workers']['rsi']['period'] = 21
        _write(source, changed)
        store.register(source, RunConfigKind.SCENARIO_SET)

        assert [len(history.versions) for history in store.history('my_set.json')] == [2]

    def test_the_first_seen_date_of_a_known_version_does_not_move(self, store, source):
        """It is the date the HISTORY reads; re-registering an unchanged file must not touch it."""
        first = store.register(source, RunConfigKind.SCENARIO_SET)
        again = store.register(source, RunConfigKind.SCENARIO_SET)

        assert again.first_seen == first.first_seen
        assert again.last_seen >= first.last_seen

    def test_the_frozen_copy_hashes_back_to_its_own_file_name(self, store, source):
        """A record that cannot check itself is not a record."""
        entry = store.register(source, RunConfigKind.SCENARIO_SET)
        frozen = store.frozen_path_of(entry.config_id)

        from python.framework.utils.config_fingerprint_utils import generate_config_fingerprint
        assert generate_config_fingerprint(json.loads(frozen.read_text())) == entry.config_id
        assert frozen.stem == entry.config_id


class TestTheThreeHashesSeparateFourKindsOfChange:
    """
    The distinction the operator asked for, and the reason one hash is not enough: a rename and
    a comment change the bytes and nothing else, while an added scenario and a changed parameter
    each move exactly one of the other two.
    """

    @staticmethod
    def _register(store, source, mutate) -> tuple:
        payload = json.loads(json.dumps(_BASE))
        mutate(payload)
        _write(source, payload)
        e = store.register(source, RunConfigKind.SCENARIO_SET)
        return e.config_id, e.param_hash, e.scope_hash

    def test_a_rename_moves_the_content_id_and_nothing_else(self, store, source):
        base = self._register(store, source, lambda p: None)
        renamed = self._register(store, source,
                                 lambda p: p['scenarios'][0].__setitem__('name', 'b'))

        assert renamed[0] != base[0], 'the bytes did not change'
        assert renamed[1] == base[1] and renamed[2] == base[2], (
            'a rename changed what the run would do')

    def test_a_comment_moves_the_content_id_and_nothing_else(self, store, source):
        base = self._register(store, source, lambda p: None)
        noted = self._register(store, source, lambda p: p.__setitem__('_comment', 'why'))

        assert noted[0] != base[0]
        assert noted[1] == base[1] and noted[2] == base[2]

    def test_an_added_scenario_moves_the_scope_and_not_the_decisions(self, store, source):
        base = self._register(store, source, lambda p: None)
        wider = self._register(store, source, lambda p: p['scenarios'].append(
            {'scenario_name': 'b', 'symbol': 'ETHUSD', 'start_date': '2026-02-01', 'enabled': True}))

        assert wider[2] != base[2], 'the scope did not move'
        assert wider[1] == base[1], 'adding a scenario changed the decisions'

    def test_a_parameter_moves_the_decisions_and_not_the_scope(self, store, source):
        base = self._register(store, source, lambda p: None)
        tuned = self._register(
            store, source,
            lambda p: p['global']['strategy_config']['workers']['rsi'].__setitem__('period', 21))

        assert tuned[1] != base[1], 'the decisions did not move'
        assert tuned[2] == base[2], 'a parameter changed the scope'

    def test_a_scenario_s_partial_strategy_is_hashed_as_the_strategy_it_runs(self, store, source):
        """A scenario that overrides one parameter decides like a global block holding it (#615)."""
        overridden = self._register(store, source, lambda p: p['scenarios'][0].__setitem__(
            'strategy_config', {'workers': {'rsi': {'period': 21}}}))
        global_21 = self._register(
            store, source,
            lambda p: p['global']['strategy_config']['workers']['rsi'].__setitem__('period', 21))

        assert overridden[1] == global_21[1]

    def test_the_order_of_the_scenarios_and_a_disabled_one_move_no_decision(self, store, source):
        """The ledger folds the scenarios it ran in sorted order — the index folds the same way."""
        def two(p, enabled=True):
            p['scenarios'].append({'scenario_name': 'b', 'symbol': 'ETHUSD', 'enabled': enabled,
                                   'start_date': '2026-02-01',
                                   'strategy_config': {'workers': {'rsi': {'period': 9}}}})
        base = self._register(store, source, lambda p: two(p))
        reversed_order = self._register(store, source,
                                        lambda p: (two(p), p['scenarios'].reverse()))
        alone = self._register(store, source, lambda p: None)
        disabled = self._register(store, source, lambda p: two(p, enabled=False))

        assert reversed_order[1] == base[1]
        assert disabled[1] == alone[1] != base[1]

    def test_a_profile_has_no_scope_hash(self, store, tmp_path):
        """It holds one symbol and no scenario list — a scope hash over nothing would be a lie."""
        profile = _write(tmp_path / 'p.json', {'profile_name': 'bot', 'symbol': 'BTCUSD'})
        entry = store.register(profile, RunConfigKind.AUTOTRADER_PROFILE)

        assert entry.scope_hash is None


class TestTheIndexDescribesItsStore:

    def test_a_fresh_store_is_not_stale(self, store, source):
        store.register(source, RunConfigKind.SCENARIO_SET)

        assert store.get_index().staleness_reason() is None

    def test_a_missing_frozen_copy_is_reported(self, store, source):
        """The index would otherwise describe bytes nobody can read back."""
        entry = store.register(source, RunConfigKind.SCENARIO_SET)
        store.frozen_path_of(entry.config_id).unlink()

        assert 'no frozen copy' in (store.get_index().staleness_reason() or '')

    def test_a_logic_version_bump_invalidates_the_index(self, store, source, monkeypatch):
        store.register(source, RunConfigKind.SCENARIO_SET)
        index = store.get_index()
        assert index.is_current()

        monkeypatch.setattr(type(index), 'LOGIC_VERSION', index.LOGIC_VERSION + 1)
        assert not index.is_current()

    def test_a_rebuild_finds_every_frozen_copy(self, store, source):
        """
        The repair path, and it is LOSSY by nature: the frozen bytes carry the identity, while
        `first_seen` and `source_path` were observations made at registration and exist nowhere
        else. The rebuild says so by leaving them empty rather than inventing them.
        """
        store.register(source, RunConfigKind.SCENARIO_SET)
        changed = json.loads(json.dumps(_BASE))
        changed['scenarios'][0]['symbol'] = 'ETHUSD'
        _write(source, changed)
        store.register(source, RunConfigKind.SCENARIO_SET)

        assert store.get_index().rebuild() == 2
        rebuilt = store.get_index().entries()
        assert len(rebuilt) == 2
        assert all(e.source_name == '' for e in rebuilt)


class TestAVariantIsRegisteredWithItsBase:
    """
    A variant run's source is the variant file and its base together (#674): one id names both and
    moves when either changes, and the hashes say what the base decides and which data it runs.
    """

    _VARIANT = {'base_scenario_set': 'my_set.json', 'variant_kind': 'stress_variant',
                'stress_test_config': {'reject_open_order': {'enabled': True, 'probability': 1.0}}}

    @pytest.fixture
    def variant(self, source) -> Path:
        """A stress variant of the source set, beside it."""
        return _write(source.parent / 'my_set_rejecting.json', self._VARIANT)

    def test_its_frozen_source_holds_the_variant_and_its_base(self, store, source, variant):
        entry = store.register(variant, RunConfigKind.SCENARIO_SET, base=source)

        assert store.read_frozen(entry.config_id, RunConfigKind.SCENARIO_SET) == {
            **self._VARIANT, VARIANT_BASE_CONTENT_KEY: _BASE}
        assert entry.source_name == 'my_set_rejecting.json'

    def test_its_id_moves_when_only_the_base_changes(self, store, source, variant):
        before = store.register(variant, RunConfigKind.SCENARIO_SET, base=source)
        changed = json.loads(json.dumps(_BASE))
        changed['global']['strategy_config']['workers']['rsi']['period'] = 21
        _write(source, changed)
        after = store.register(variant, RunConfigKind.SCENARIO_SET, base=source)

        assert after.config_id != before.config_id
        assert after.param_hash != before.param_hash
        assert [v.config_id for v in store.history('my_set_rejecting.json')[0].versions] == [
            before.config_id, after.config_id]

    def test_its_hashes_are_its_bases(self, store, source, variant):
        as_variant = store.register(variant, RunConfigKind.SCENARIO_SET, base=source)
        as_base = store.register(source, RunConfigKind.SCENARIO_SET)

        assert as_variant.config_id != as_base.config_id
        assert (as_variant.param_hash, as_variant.scope_hash) == (
            as_base.param_hash, as_base.scope_hash)


class TestARunIsCountedAgainstItsConfiguration:

    def test_note_run_increments_and_registration_preserves_the_count(self, store, source):
        entry = store.register(source, RunConfigKind.SCENARIO_SET)
        store.note_run(entry.config_id)
        store.note_run(entry.config_id)
        store.register(source, RunConfigKind.SCENARIO_SET)

        assert store.get_index().by_id(entry.config_id).run_count == 2

    def test_an_unknown_id_is_ignored_rather_than_raising(self, store):
        store.note_run('not_a_registered_id')


class TestAVersionKnowsWhichFileItCameFrom:
    """
    #674: file names repeat, so a version records its file by its path in the project. Two files of
    one name then have two histories, and a run recorded by file name alone can still be named.
    """

    @pytest.fixture
    def twins(self, store, tmp_path, monkeypatch):
        """Two files of one name and different content, both registered."""
        monkeypatch.setenv(DATA_HOME_ENV, str(tmp_path))
        entries = {}
        for folder, symbol in (('production', 'BTCUSD'), ('mock', 'ETHUSD')):
            path = tmp_path / 'configs' / folder / 'my_bot.json'
            path.parent.mkdir(parents=True)
            _write(path, {'strategy_config': {}, 'symbol': symbol})
            entries[folder] = store.register(path, RunConfigKind.AUTOTRADER_PROFILE)
        return entries

    def test_the_path_asks_for_one_file_and_the_file_name_for_both(self, store, twins):
        def ids(name):
            return [version.config_id for version in store.get_index().versions_of(name)]

        assert twins['mock'].configuration_name == 'configs/mock/my_bot.json'
        assert ids('configs/mock/my_bot.json') == [twins['mock'].config_id]
        assert ids('my_bot.json') == [twins['production'].config_id, twins['mock'].config_id]
        assert [(h.source_name, len(h.versions)) for h in store.history('my_bot.json')] == [
            ('configs/production/my_bot.json', 1), ('configs/mock/my_bot.json', 1)], \
            'a version was compared with one of another file'

    def test_a_kind_this_code_does_not_know_stops_no_other_name(self, store, twins):
        """An index a newer version wrote into is still asked by name."""
        index = store.get_index()
        frame = index.read()
        frame.loc[frame['config_id'] == twins['mock'].config_id, ['kind', 'source_name']] = [
            'a_later_kind', 'later.json']
        frame.to_parquet(index.get_path())

        assert len(index.versions_of('configs/production/my_bot.json')) == 1

    def test_a_row_written_before_the_field_is_read_from_its_path(self, store, twins, monkeypatch):
        index = store.get_index()
        index.read().drop(columns='configuration_name').to_parquet(index.get_path())
        monkeypatch.setattr(run_config_store_module, 'AppConfigManager', lambda: MagicMock(
            get_run_configs_path=lambda: str(index.get_path().parent)))

        assert [v.config_id for v in index.versions_of('configs/mock/my_bot.json')] == [
            twins['mock'].config_id]
        assert registered_configuration_names() == {
            (twins[folder].config_id, 'my_bot.json'): f'configs/{folder}/my_bot.json'
            for folder in twins}

    def test_a_file_outside_the_project_and_a_document_name_no_file(
            self, store, tmp_path_factory, monkeypatch):
        outside = _write(tmp_path_factory.mktemp('outside') / 'my_set.json', _BASE)
        store.register(outside, RunConfigKind.SCENARIO_SET)
        store.register_document({'kind': 'x'}, RunConfigKind.BROKER_CONFIG)
        index = store.get_index()
        monkeypatch.setattr(run_config_store_module, 'AppConfigManager', lambda: MagicMock(
            get_run_configs_path=lambda: str(index.get_path().parent)))

        assert registered_configuration_names() == {}
        index.read().drop(columns='configuration_name').to_parquet(index.get_path())
        assert registered_configuration_names() == {}, 'a row older than the field answers the same'


class TestADocumentWithoutAFileIsFrozenByContent:
    """
    The rendered profile and the broker configuration (#547) have no source file: they are what a
    session ran with, assembled at its start. Frozen by content like everything else, and found
    by their id only — never by a file name, or a profile's history would hand back its own
    rendering as its newest version.
    """

    _DOC = {'kind': 'autotrader_rendered', 'blocks': {'symbol': 'BTCUSD'}, 'strategy_config': {}}

    def test_the_same_document_is_one_entry_and_one_copy(self, store):
        first = store.register_document(self._DOC, RunConfigKind.AUTOTRADER_RENDERED)
        second = store.register_document(dict(self._DOC), RunConfigKind.AUTOTRADER_RENDERED)

        assert first.config_id == second.config_id
        assert first.first_seen == second.first_seen
        frozen = store.frozen_path_of(first.config_id)
        assert frozen.parent.name == 'autotrader_rendered'
        assert json.loads(frozen.read_text()) == self._DOC

    def test_a_changed_document_mints_a_new_id(self, store):
        first = store.register_document(self._DOC, RunConfigKind.BROKER_CONFIG)
        changed = {**self._DOC, 'blocks': {'symbol': 'ETHUSD'}}
        second = store.register_document(changed, RunConfigKind.BROKER_CONFIG)

        assert first.config_id != second.config_id
        assert store.frozen_path_of(second.config_id).parent.name == 'broker_configs'

    def test_a_document_never_answers_a_lookup_by_file_name(self, store, tmp_path):
        profile = _write(tmp_path / 'bot.json', {'strategy_config': {'workers': {}}})
        source = store.register(profile, RunConfigKind.AUTOTRADER_PROFILE)
        rendered = store.register_document(self._DOC, RunConfigKind.AUTOTRADER_RENDERED)

        assert (rendered.source_name, rendered.source_path) == ('', '')
        assert [v.config_id for v in store.history('bot.json')[0].versions] == [source.config_id]

    def test_a_source_kind_is_refused_from_content(self, store):
        with pytest.raises(ValueError, match='registered from its file'):
            store.register_document(self._DOC, RunConfigKind.AUTOTRADER_PROFILE)

    def test_a_document_reads_back_by_its_id_and_kind(self, store):
        rendered = store.register_document(self._DOC, RunConfigKind.AUTOTRADER_RENDERED)
        assert store.read_frozen(rendered.config_id, RunConfigKind.AUTOTRADER_RENDERED) == self._DOC
        with pytest.raises(ValueError, match='not a broker_config one'):
            store.read_frozen(rendered.config_id, RunConfigKind.BROKER_CONFIG)
        with pytest.raises(FileNotFoundError, match='holds no document'):
            store.read_frozen('0' * 16, RunConfigKind.AUTOTRADER_RENDERED)

    def test_a_rebuild_finds_the_documents_by_their_directory(self, store):
        rendered = store.register_document(self._DOC, RunConfigKind.AUTOTRADER_RENDERED)
        broker = store.register_document({'symbols': {}}, RunConfigKind.BROKER_CONFIG)

        assert store.get_index().rebuild() == 2
        kinds = {e.config_id: e.kind for e in store.get_index().entries()}
        assert kinds == {rendered.config_id: RunConfigKind.AUTOTRADER_RENDERED,
                         broker.config_id: RunConfigKind.BROKER_CONFIG}


_KRAKEN_SEED = Path('configs/brokers/kraken/kraken_spot_broker_config.json')


class TestARunFreezesTheBrokerConfigurationItTradesWith:
    """freeze_broker_config: one path for a session and a backtest (#547)."""

    def test_the_content_is_frozen_and_named_on_the_configuration(self, tmp_path, monkeypatch):
        store_dir = tmp_path / 'run_configs'
        monkeypatch.setattr(AppConfigManager, 'get_run_configs_path', lambda self: str(store_dir))
        config = BrokerConfigFactory.build_broker_config(_KRAKEN_SEED)
        logger = MagicMock()

        freeze_broker_config(config, logger)

        frozen_id = config.get_frozen_config_id()
        frozen = json.loads(RunConfigStore(store_dir).frozen_path_of(frozen_id).read_text())
        assert frozen == to_plain(config.adapter.broker_config)
        assert f'frozen as broker_config {frozen_id[:12]}' in logger.info.call_args.args[0]

    def test_a_store_that_cannot_be_written_costs_the_record_not_the_run(self, monkeypatch):
        def _refuse(*_args, **_kwargs):
            raise OSError('read-only file system')

        monkeypatch.setattr(RunConfigStore, 'register_document', _refuse)
        config = BrokerConfigFactory.build_broker_config(_KRAKEN_SEED)
        logger = MagicMock()

        freeze_broker_config(config, logger)

        assert config.get_frozen_config_id() == ''
        assert 'could not be frozen' in logger.warning.call_args.args[0]

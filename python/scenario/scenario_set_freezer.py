"""
Scenario set freezer — a scenario set a run NAMES but does not run, frozen beside it (#628, #674).

A start names the backtest that tested it (`deployment.tested_by`), and a stress variant names the
set it derives from. Either way the named set is identified the way a backtest of it identifies
itself — its file's content id and its rendered document's id — and both are frozen in the run-config
store, so the record keeps what it named even after the file changes. Registered without counting a
run: no backtest of the set ran here, and its run count is the number of backtests that did.
"""

import json
from pathlib import Path
from typing import List

from python.configuration.app_config_manager import AppConfigManager
from python.framework.exceptions.file_lock_errors import FileLockHeldError
from python.framework.store.abstract_store_index import SESSION_INDEX_LOCK_WAIT_S
from python.framework.store.run_config_store import RunConfigStore
from python.framework.types.config_types.robustness_config_types import RobustnessConfig
from python.framework.types.run_config_types import RunConfigKind
from python.framework.types.scenario_types.scenario_set_types import FrozenSetIds, LoadedScenarioConfig
from python.framework.utils.config_fingerprint_utils import generate_config_fingerprint
from python.scenario.rendered_scenario_set_builder import render_scenario_set


def freeze_named_set(loaded: LoadedScenarioConfig, write: bool = True) -> FrozenSetIds:
    """
    Name a scenario set by its content, and freeze its file and its rendered document.

    Both ids are computed before the store is touched — the same fingerprints a backtest of the set
    records — so they survive a store that cannot be written. A store that cannot be written, a
    file that cannot be read again or a set that cannot be rendered never fails the caller: the
    result says what could not be frozen and why, and the caller logs it.

    Args:
        loaded: The named set, loaded — a variant's own variant block included in its rendering
        write: Whether the two are frozen; False computes the ids and leaves the store closed, for a
            caller that starts no run

    Returns:
        The two ids, whether the rendered document was frozen, and what could not be frozen and
        why; a file that cannot be read again names neither id
    """
    failures: List[str] = []
    set_file = Path(loaded.config_path)
    try:
        config_id = generate_config_fingerprint(json.loads(set_file.read_text(encoding='utf-8')))
    except (OSError, ValueError) as error:
        return FrozenSetIds(config_id=None, rendered_config_id=None,
                            freeze_failure=f'its file could not be read again '
                                           f'({type(error).__name__}: {error})')
    try:
        document = render_scenario_set(loaded.scenarios, loaded.run_purpose,
                                       loaded.features_beyond_venue,
                                       loaded.robustness or RobustnessConfig(), AppConfigManager(),
                                       variant=loaded.variant)
        rendered_config_id = generate_config_fingerprint(document)
    except Exception as error:
        document = None
        rendered_config_id = None
        failures.append(f'its rendered document was not frozen ({type(error).__name__}: {error})')
    if not write:
        return FrozenSetIds(config_id=config_id, rendered_config_id=rendered_config_id,
                            freeze_failure='; '.join(failures))
    try:
        store = RunConfigStore(Path(AppConfigManager().get_run_configs_path()))
        store.set_index_lock_wait_s(SESSION_INDEX_LOCK_WAIT_S)
    except (OSError, ValueError, KeyError) as error:
        failures.append(f'the run-config store could not be opened ({type(error).__name__}: {error})')
        return FrozenSetIds(config_id=config_id, rendered_config_id=rendered_config_id,
                            freeze_failure='; '.join(failures))
    try:
        config_id = store.register(set_file, RunConfigKind.SCENARIO_SET).config_id
    except (OSError, ValueError, KeyError, FileLockHeldError) as error:
        failures.append(f'its file was not frozen ({type(error).__name__}: {error})')
    rendered_frozen = False
    if document is not None:
        try:
            rendered_config_id = store.register_document(
                document, RunConfigKind.SCENARIO_SET_RENDERED).config_id
            rendered_frozen = True
        except Exception as error:
            failures.append(f'its rendered document was not frozen ({type(error).__name__}: {error})')
    return FrozenSetIds(config_id=config_id, rendered_config_id=rendered_config_id,
                        rendered_frozen=rendered_frozen, freeze_failure='; '.join(failures))

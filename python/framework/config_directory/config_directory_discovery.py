"""
FiniexTestingIDE - Config Directory Discovery (#554)

The walk that finds every file that could be a run configuration — and nothing else: a path, a
`stat`, and the root it was found under. No file is opened here, nothing is created and nothing is
logged; the reading happens in the builder, and only for files whose `stat` changed.

Every file is a candidate of its own, whatever others are called: what tells them apart is their
configuration name, which holds the folder (`config_name_resolver`, #674).
"""

import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from python.configuration.app_config_manager import AppConfigManager
from python.framework.types.config_directory_types import ConfigOrigin, DiscoveredConfigFile

# Directories a walk never enters by name. Hidden ones are skipped by their leading dot — the
# run-patch home a strategy repository keeps inside itself (#551) among them.
_SKIPPED_DIR_NAMES = frozenset({'__pycache__', 'node_modules'})

# Folders read, and files stamped, at once. Every one is a request to the file system that mostly
# waits: across the container's bridged drive 840 folders took 5.6 s one after another and 0.5 s
# eight at a time, and 32 at a time gained nothing more (2026-12-28).
_REQUESTS_AT_ONCE = 8


def discover_config_files(app_config: AppConfigManager) -> List[DiscoveredConfigFile]:
    """
    Every JSON file under every configuration root.

    Args:
        app_config: Supplies the roots

    Returns:
        One candidate per file, in root order — a file two configured roots both reach is one
    """
    candidates: Dict[Path, DiscoveredConfigFile] = {}
    for root, origin in _roots(app_config):
        for candidate in _walk(root, origin):
            candidates.setdefault(candidate.path.absolute(), candidate)
    return list(candidates.values())


def config_roots(app_config: AppConfigManager) -> List[Path]:
    """
    The folders the walk covers.

    Args:
        app_config: Supplies the configured paths

    Returns:
        The roots, the operator's own first
    """
    return [root for root, _ in _roots(app_config)]


def is_user_owned(path: Path) -> bool:
    """
    Whether a configuration file is the user's own — under `user_configs/` or a user algo
    directory, the roots the walk covers besides `configs/` (#576).

    A file anywhere else is neither: a test's temporary copy and a fixture production's workspace
    belong to no root, and keep what they declare.

    Args:
        path: The configuration file

    Returns:
        True when it lies under one of those roots
    """
    resolved = Path(path).resolve()
    return any(resolved.is_relative_to(root.resolve())
               for root, origin in _roots(AppConfigManager())
               if origin is not ConfigOrigin.CONFIGS)


def profile_homes(app_config: AppConfigManager) -> List[Path]:
    """
    Every root an AutoTrader profile may live under — the shipped and the workspace profile trees
    and each user algo directory (#581).

    Args:
        app_config: Supplies the configured paths

    Returns:
        The roots, as configured
    """
    return [Path(app_config.get_autotrader_profiles_path()),
            Path(app_config.get_user_autotrader_profiles_path()),
            *(Path(directory) for directory in app_config.get_user_algo_dirs())]


def scenario_set_roots(app_config: AppConfigManager) -> List[Path]:
    """
    The folders a scenario set named by a run, or by a variant as its base, is searched in.

    Args:
        app_config: Supplies the configured paths

    Returns:
        The roots, the operator's own first
    """
    return [Path(app_config.get_user_scenario_sets_path()),
            *(Path(directory) for directory in app_config.get_user_algo_dirs()),
            Path(app_config.get_scenario_sets_path())]


def _roots(app_config: AppConfigManager) -> List[Tuple[Path, ConfigOrigin]]:
    """
    The directories the walk covers, each with its origin.

    Args:
        app_config: Supplies the configured paths

    Returns:
        (root, origin) per root
    """
    roots = [
        (Path(app_config.get_user_scenario_sets_path()), ConfigOrigin.USER_CONFIGS),
        (Path(app_config.get_user_autotrader_profiles_path()), ConfigOrigin.USER_CONFIGS),
    ]
    roots += [(Path(directory), ConfigOrigin.USER_ALGOS)
              for directory in app_config.get_user_algo_dirs()]
    roots += [
        (Path(app_config.get_scenario_sets_path()), ConfigOrigin.CONFIGS),
        (Path(app_config.get_autotrader_profiles_path()), ConfigOrigin.CONFIGS),
    ]
    return roots


def json_files_under(root: Path) -> List[Path]:
    """
    The JSON files under one directory, recursively, skipping hidden and bytecode directories —
    the walk every reader of the configuration roots shares, so none of them crosses a `.git`.

    Args:
        root: The directory to walk; a missing one yields nothing and is never created

    Returns:
        The files, sorted within each directory
    """
    if not root.is_dir():
        return []
    # Level by level, because a folder's own folders are known only once it has been read
    scanned: Dict[Path, Tuple[List[Path], List[Path]]] = {}
    level = [root]
    with ThreadPoolExecutor(max_workers=_REQUESTS_AT_ONCE) as pool:
        while level:
            scanned.update(zip(level, pool.map(_scan_folder, level)))
            level = [sub_folder for folder in level for sub_folder in scanned[folder][0]]

    # Put back into the order of a walk that goes down each folder in turn, sorted, so a same-named
    # file inside one root resolves the same way on every walk
    files: List[Path] = []
    pending = [root]
    while pending:
        sub_folders, json_files = scanned[pending.pop()]
        files += json_files
        pending += reversed(sub_folders)
    return files


def _scan_folder(folder: Path) -> Tuple[List[Path], List[Path]]:
    """
    One folder's sub-folders to walk and its JSON files, each sorted by name.

    Args:
        folder: The folder to read; one that cannot be read counts as empty

    Returns:
        The sub-folders — hidden, bytecode and linked ones left out — and the JSON files
    """
    sub_folders: List[Path] = []
    json_files: List[Path] = []
    try:
        with os.scandir(folder) as entries:
            for entry in entries:
                # Left out BEFORE descending: a repository's `.git` holds most of its entries
                if entry.name.startswith('.'):
                    continue
                if entry.is_dir():
                    if entry.name not in _SKIPPED_DIR_NAMES and not entry.is_symlink():
                        sub_folders.append(folder / entry.name)
                elif entry.name.endswith('.json'):
                    json_files.append(folder / entry.name)
    except OSError:
        return [], []
    return sorted(sub_folders), sorted(json_files)


def _stat_of(path: Path) -> Optional[os.stat_result]:
    """
    A file's stat.

    Args:
        path: The file

    Returns:
        Its stat, or None when it is gone or cannot be read
    """
    try:
        return path.stat()
    except OSError:
        return None


def _walk(root: Path, origin: ConfigOrigin) -> List[DiscoveredConfigFile]:
    """
    The JSON files under one root as candidates, each with its stat.

    Args:
        root: The directory to walk; a missing one yields nothing and is never created
        origin: Its origin

    Returns:
        One candidate per JSON file
    """
    candidates = []
    paths = json_files_under(root)
    with ThreadPoolExecutor(max_workers=_REQUESTS_AT_ONCE) as pool:
        stats = list(pool.map(_stat_of, paths))
    for path, stat in zip(paths, stats):
        if stat is None:
            continue
        candidates.append(DiscoveredConfigFile(
            path=path, origin=origin, mtime=stat.st_mtime, size=stat.st_size))
    return candidates

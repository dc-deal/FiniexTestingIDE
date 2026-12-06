"""
Recompute the stored `param_hash` of every registered configuration from its frozen copy, once,
after the run-config index began hashing a scenario's own strategy block merged over the global
one (#615).

Until then a scenario that declared only the parameters it overrides was hashed as that fragment,
while the ledger hashed the strategy the scenario actually ran — so a set with a partial
per-scenario block carried a `param_hash` that matched no run row, and its first registration
after the change would read as a change to what the algo decides. The frozen copy is the content
the hash is defined over, so the recomputed value is exactly the one a new registration writes.

A single-use migration, not a permanent code path: nothing imports it. Only `param_hash` moves;
every other column stays as it was. The index cannot be rebuilt without loss — `first_seen`,
`source_path` and `run_count` exist nowhere else — so it is updated row by row under its own lock,
never rebuilt.

Usage:
    python python/experiments/recompute_run_config_param_hash.py --preview
    python python/experiments/recompute_run_config_param_hash.py
"""

import argparse
import dataclasses
import json
from pathlib import Path
from typing import List, Tuple

from python.configuration.app_config_manager import AppConfigManager
from python.framework.store.run_config_index import FROZEN_SUBDIR, RunConfigIndex
from python.framework.store.run_config_store import param_hash_of
from python.framework.types.run_config_types import RunConfigEntry


def _moved_entries(root: Path, index: RunConfigIndex) -> Tuple[List[Tuple[RunConfigEntry, str]], int]:
    """
    The registered configurations whose recomputed hash differs from the stored one.

    Args:
        root: The run-config store's root
        index: Its index

    Returns:
        (each moved entry with its new hash, the number of entries without a frozen copy)
    """
    moved, missing = [], 0
    for entry in index.entries():
        if not entry.param_hash:
            continue
        frozen = root / FROZEN_SUBDIR[entry.kind] / entry.frozen_file
        if not frozen.exists():
            missing += 1
            continue
        recomputed = param_hash_of(json.loads(frozen.read_text(encoding='utf-8')))
        if recomputed != entry.param_hash:
            moved.append((entry, recomputed))
    return moved, missing


def main() -> None:
    """
    Recompute, list what moves, and write it unless previewing.
    """
    parser = argparse.ArgumentParser(description='Recompute the run-config index param_hash (#615)')
    parser.add_argument('--preview', action='store_true', help='List what would move; write nothing')
    args = parser.parse_args()

    root = Path(AppConfigManager().get_run_configs_path())
    index = RunConfigIndex(root)
    with index.updating():
        moved, missing = _moved_entries(root, index)
        for entry, recomputed in moved:
            print(f'{entry.kind.value:<22} {entry.source_name or entry.config_id[:12]:<48} '
                  f'{entry.param_hash[:12]} → {recomputed[:12]}')
            if not args.preview:
                index.upsert(dataclasses.replace(entry, param_hash=recomputed))
    print(f'{len(moved)} entr{"y" if len(moved) == 1 else "ies"} '
          f'{"would move" if args.preview else "moved"}; {missing} without a frozen copy')


if __name__ == '__main__':
    main()

"""
FiniexTestingIDE - Retire `warn_on_parameter_override` from a workspace app_config.json
(#674, single-use)

The flag switched the old override lines at a backtest's load on and off. The display at a run's
start replaced both, and the key left the shipped `app_config.json` and its model. A workspace
`user_configs/app_config.json` that still names it is now refused at load: the configuration model
forbids a key it does not know. This removes the key's line — and, where the key was its section's
last, the comma that ended the line before — so the file keeps its layout and every other value. A
file it cannot edit that way is left alone, with what to remove by hand.

Single-use: nothing imports it, and it goes once the workspaces it serves are migrated.

    python python/experiments/retire_warn_on_parameter_override.py --dry-run
    python python/experiments/retire_warn_on_parameter_override.py --apply
"""

import argparse
import json
import re
from pathlib import Path
from typing import Optional

from python.configuration.data_home import workspace_path

_SECTION = 'console_logging'
_KEY = 'warn_on_parameter_override'
# The key's own line; its comma, when another key comes after it, is the line's last group
_KEY_LINE = re.compile(r'^[ \t]*"' + _KEY + r'"[ \t]*:[ \t]*(?:true|false)[ \t]*(,?)[ \t]*\r?\n', re.MULTILINE)
# The comma that ends a line, before its line break
_LINE_END_COMMA = re.compile(r',([ \t]*\r?\n)\Z')


def without_flag(text: str) -> Optional[str]:
    """
    The file's text without the retired key's line.

    Args:
        text: The workspace app_config.json as it stands

    Returns:
        The new text; None when the file does not name the key. A key that does not stand on a line
        of its own is refused with a ValueError: removing it would rewrite the file
    """
    document = json.loads(text)
    if _KEY not in document.get(_SECTION, {}):
        return None
    expected = dict(document)
    expected[_SECTION] = {key: value for key, value in document[_SECTION].items() if key != _KEY}
    match = _KEY_LINE.search(text)
    if match is not None:
        before, after = text[:match.start()], text[match.end():]
        if not match.group(1):
            # The key was its section's last: the line before loses the comma that led to it
            before = _LINE_END_COMMA.sub(r'\1', before)
        new_text = before + after
        try:
            if json.loads(new_text) == expected:
                return new_text
        except json.JSONDecodeError:
            pass
    raise ValueError(f'{_SECTION}.{_KEY} does not stand on a line of its own — remove it by hand')


def main() -> int:
    """
    Remove the retired key from the workspace app_config.json, or say what would be removed.

    Returns:
        The exit code
    """
    parser = argparse.ArgumentParser(
        description='Retire warn_on_parameter_override from user_configs/app_config.json')
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--dry-run', action='store_true', help='Say what would change, change nothing')
    mode.add_argument('--apply', action='store_true', help='Remove the key')
    args = parser.parse_args()

    path: Path = workspace_path('app_config.json')
    if not path.exists():
        print(f'No workspace app_config.json at {path} — nothing to migrate.')
        return 0
    try:
        new_text = without_flag(path.read_text(encoding='utf-8'))
    except ValueError as error:
        print(f'{path}: {error}; the file was left as it is.')
        return 1
    if new_text is None:
        print(f'{path} does not name {_SECTION}.{_KEY} — nothing to migrate.')
        return 0
    if args.dry_run:
        print(f'Would remove {_SECTION}.{_KEY} from {path}.')
        return 0
    path.write_text(new_text, encoding='utf-8')
    print(f'Removed {_SECTION}.{_KEY} from {path}.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

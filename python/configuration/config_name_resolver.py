"""
FiniexTestingIDE - Config Name Resolver (#674)

What a configuration file is called, and which file a name means.

A configuration's name is its path as the project writes it — `configs/scenario_sets/my_set.json`,
`user_algos/my_algo/my_set.json` — below the data home or the project root, the way a strategy file
is named. The folder is part of the name, because file names repeat: the security study's five
real-money profiles and their five mock rehearsals share theirs.

A caller may write less than the whole name — the file name alone, or a path that begins below one
of the folders searched. That is a search, and it answers only when ONE file fits: with several, the
reference is refused and the error lists them. Taking the first would run whichever file the walk
met, and the reader of the command could not see that there was a second.
"""

import os
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple, Union

from python.configuration.data_home import get_data_home, resolve_in_data_home
from python.framework.config_directory.config_directory_discovery import json_files_under
from python.framework.exceptions.config_name_errors import AmbiguousConfigNameError

# The JSON files under each root searched so far. Remembered for the life of the process: a run
# resolves its set, a variant's base and a profile's backtest, and the walk costs one request per
# folder. A reference it holds no file for walks again, so a file written since is found; a second
# file of a name already remembered is not noticed until then.
_WALKED: Dict[Path, List[Path]] = {}


def configuration_name(path: Union[str, Path]) -> str:
    """
    The name of a configuration file: its path below the data home or the project root.

    Read off the path as written — no link is followed, so a linked folder keeps the name it has
    in the project.

    Args:
        path: The file, absolute or relative to the working directory

    Returns:
        The name, with forward slashes; the file name alone for a file outside both
    """
    return _name_in_the_project(path) or Path(path).name


def find_configuration(reference: str, roots: Sequence[Path],
                       files: Optional[Sequence[Path]] = None) -> Optional[Path]:
    """
    The file a reference to a configuration means.

    A path is looked up below the data home, then below the project root. Anything else is searched
    for under the roots: the one file whose path ends with the reference.

    Args:
        reference: A configuration name, an absolute path, a file name, or the last folders of a
            path and its file name (`backtesting/my_set.json`)
        roots: The folders to search, recursively
        files: The files to search instead of walking the roots — those of them that lie under a
            root. For a caller that has just walked and must see the tree as it is now, where this
            module remembers a walk for the life of its process

    Returns:
        The file, or None when there is none; a reference several files fit is refused with
        AmbiguousConfigNameError
    """
    given = Path(reference)
    for candidate in dict.fromkeys((resolve_in_data_home(given), given)):
        if candidate.is_file():
            return candidate
    if given.is_absolute():
        return None

    if files is not None:
        return _only_match(reference, _ending_with(
            given.parts, (file for file in files if any(file.is_relative_to(root) for root in roots))))

    walked_before = any(root.absolute() in _WALKED for root in roots)
    matches = _files_ending_with(given.parts, roots)
    if not matches and walked_before:
        for root in roots:
            _WALKED.pop(root.absolute(), None)
        matches = _files_ending_with(given.parts, roots)
    return _only_match(reference, matches)


def _only_match(reference: str, matches: Sequence[Path]) -> Optional[Path]:
    """
    The one file a search found.

    Args:
        reference: What was searched for
        matches: The files it fits

    Returns:
        The file, or None when there is none; several are refused with AmbiguousConfigNameError
    """
    if len(matches) > 1:
        # One outside the project has no name to tell it apart by, so its whole path is given
        names = sorted(_name_in_the_project(match) or str(match) for match in matches)
        raise AmbiguousConfigNameError(
            f"'{reference}' is the name of {len(matches)} configuration files: {', '.join(names)}. "
            f'Name the one you mean by its path.', matches=matches)
    return matches[0] if matches else None


def _name_in_the_project(path: Union[str, Path]) -> Optional[str]:
    """
    A file's path below the data home or the project root.

    Args:
        path: The file, absolute or relative to the working directory

    Returns:
        The path with forward slashes, or None for a file outside both
    """
    absolute = Path(os.path.normpath(Path.cwd() / path))
    bases = [base for base in (get_data_home(), Path.cwd())
             if base is not None and absolute.is_relative_to(base)]
    if not bases:
        return None
    # One may lie inside the other; the inner one gives the name that holds after a deploy
    innermost = max(bases, key=lambda base: len(base.parts))
    return absolute.relative_to(innermost).as_posix()


def _files_ending_with(parts: Tuple[str, ...], roots: Sequence[Path]) -> List[Path]:
    """
    Every existing file under the roots whose path ends with the given parts.

    Args:
        parts: The last folders and the file name
        roots: The folders to search

    Returns:
        The files, each once even where one root lies inside another or links to it
    """
    for root in roots:
        key = root.absolute()
        if key not in _WALKED:
            _WALKED[key] = json_files_under(root)
    return _ending_with(parts, (path for root in roots for path in _WALKED[root.absolute()]))


def _ending_with(parts: Tuple[str, ...], files: Iterable[Path]) -> List[Path]:
    """
    The existing files among some whose path ends with the given parts.

    Args:
        parts: The last folders and the file name
        files: The files to look through

    Returns:
        The files that fit, each once even where two paths lead to it
    """
    found: Dict[Path, Path] = {}
    for path in files:
        if path.parts[-len(parts):] == parts and path.is_file():
            found.setdefault(path.resolve(), path)
    return list(found.values())

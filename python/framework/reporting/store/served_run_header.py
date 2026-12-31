"""
A run's header as the API serves it (#582): the record itself, with every path relative.

The header's code identity names where code was loaded from as the machine saw it —
`/app/user_algos/my_bot/decision.py`. Served as written, that would put this installation's
directory layout, and the name of an operator's private workspace, on the wire. What a reader needs
is WHICH repository and WHERE inside it, so every path is served relative to a repository the run
recorded, and a path that lies in none is reduced to its file name — a repository outside this one
to its directory's name, longer only where two would read alike. The record on disk is never changed.

Every field that can hold a path is covered: a repository's `root` and `patch_ref`, and a
component's `name` (a decision is recorded under its type, which may be a path), `type`,
`source_path` and `repository`. The porcelain lines in `changes` and `patch_excluded` are relative
to their repository by construction.
"""

from pathlib import PurePosixPath
from typing import Dict, List, Optional

from python.framework.types.api.report_types import RunHeader
from python.framework.types.run_origin_types import (
    CodeIdentity,
    ComponentIdentity,
    RepositoryState,
)
from python.framework.utils.served_path_utils import (
    distinct_outside_names,
    normal_path,
    relative_served_path,
)


def served_run_header(header: RunHeader) -> RunHeader:
    """
    The header with every path in its code identity relative to a repository it recorded.

    Args:
        header: The run's header as recorded

    Returns:
        A copy whose repository roots, patch references and component paths are relative
    """
    identity = header.code_identity
    if identity is None:
        return header
    framework_root = _root_of(identity.framework)
    roots = recorded_repository_roots(identity)
    names = _repository_names(identity, framework_root)
    served = CodeIdentity(
        framework=_served_repository(identity.framework, framework_root, names),
        repositories=[_served_repository(repository, framework_root, names)
                      for repository in identity.repositories],
        components=[_served_component(component, roots, names)
                    for component in identity.components],
    )
    return header.model_copy(update={'code_identity': served})


def recorded_repository_roots(identity: Optional[CodeIdentity]) -> List[PurePosixPath]:
    """
    The repositories a run recorded, as roots a path of its records can be named relative to.

    Args:
        identity: The run's code identity; None on a run that recorded none

    Returns:
        The roots, this repository's first
    """
    if identity is None:
        return []
    return [root for root in map(_root_of, [identity.framework, *identity.repositories])
            if root is not None]


def _repository_names(identity: CodeIdentity,
                      framework_root: Optional[PurePosixPath]) -> Dict[str, str]:
    """
    How each repository the header names is served — once for the whole header, because a
    component's `repository` is joined to a repository's `root` by it.

    Args:
        identity: The run's code identity
        framework_root: This repository's root as the run recorded it

    Returns:
        The repository as recorded → its served name
    """
    recorded = {repository.root for repository in [identity.framework, *identity.repositories]
                if repository is not None and repository.root}
    recorded.update(component.repository for component in identity.components
                    if component.repository)
    names: Dict[str, str] = {}
    outside: Dict[str, PurePosixPath] = {}
    for root in recorded:
        path, absolute = normal_path(root)
        if absolute and (framework_root is None or not path.is_relative_to(framework_root)):
            outside[root] = path
        else:
            names[root] = relative_served_path(root, [framework_root] if framework_root else [])
    distinct = distinct_outside_names(outside.values(), set(names.values()))
    return {**names, **{root: distinct[path] for root, path in outside.items()}}


def _root_of(repository: Optional[RepositoryState]) -> Optional[PurePosixPath]:
    """
    A repository's root as a path, when it states one.

    Args:
        repository: The repository's recorded state

    Returns:
        Its root, or None
    """
    if repository is None or not repository.root:
        return None
    return normal_path(repository.root)[0]


def _served_repository(repository: Optional[RepositoryState],
                       framework_root: Optional[PurePosixPath],
                       names: Dict[str, str]) -> Optional[RepositoryState]:
    """
    A repository's state with its root and its patch reference relative to this repository —
    `.` for this one, its path inside this one (`user_algos`, `user_algos/vendor/lib`) for one
    within it, its directory's name for one outside.

    Args:
        repository: The repository's recorded state
        framework_root: This repository's root as the run recorded it
        names: How each recorded repository is served

    Returns:
        The served copy
    """
    if repository is None:
        return None
    own = _root_of(repository)
    base = [framework_root] if framework_root else []
    return repository.model_copy(update={
        'root': names.get(repository.root, repository.root),
        'patch_ref': relative_served_path(repository.patch_ref, ([own] if own else []) + base),
    })


def _served_component(component: ComponentIdentity, roots: List[PurePosixPath],
                      names: Dict[str, str]) -> ComponentIdentity:
    """
    A component's identity with every path in it relative: its `source_path` to its own
    repository, its `name` and `type` — a decision's name IS its type — to this repository
    first, and its `repository` named the way a repository's root is.

    Args:
        component: The component as recorded
        roots: Every repository root the run recorded, this repository's first
        names: How each recorded repository is served

    Returns:
        The served copy
    """
    own = [normal_path(component.repository)[0]] if component.repository else []
    return component.model_copy(update={
        'name': relative_served_path(component.name, roots),
        'type': relative_served_path(component.type, roots),
        'source_path': relative_served_path(component.source_path, own + roots),
        'repository': names.get(component.repository, component.repository),
    })

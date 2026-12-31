"""
The two code stands a caller names by revision, as full commits (#641).
"""

from typing import List, Optional, Tuple

from python.framework.types.behaviour_comparison_types import StandCommits
from python.framework.utils.git_info_utils import resolve_commit

# One stand as named: the framework revision, and the strategy revision or None
StandRevisions = Tuple[str, Optional[str]]


def resolve_stands(framework_root: str, strategy_root: Optional[str], old: StandRevisions,
                   new: StandRevisions
                   ) -> Tuple[str, Optional[StandCommits], Optional[StandCommits]]:
    """
    Both stands' revisions as full commits.

    Args:
        framework_root: The framework repository; '' where there is none
        strategy_root: The strategy repository; None where the stands name no strategy revision
        old: The stand that runs now
        new: The stand that is to be deployed

    Returns:
        (why they cannot be resolved, '' where they can; the old stand; the new stand)
    """
    if not framework_root:
        return ('the code this runs from is in no repository; name the framework repository'
                ), None, None
    stands: List[StandCommits] = []
    for framework_revision, strategy_revision in (old, new):
        framework = resolve_commit(framework_root, framework_revision)
        if framework is None:
            return (f'{framework_revision} names no commit of the framework repository '
                    f'{framework_root}'), None, None
        strategy = None
        if strategy_revision is not None:
            if strategy_root is None:
                return ('a strategy revision was given, and no strategy repository'), None, None
            strategy = resolve_commit(strategy_root, strategy_revision)
            if strategy is None:
                return (f'{strategy_revision} names no commit of the strategy repository '
                        f'{strategy_root}'), None, None
        stands.append(StandCommits(framework_commit=framework, strategy_commit=strategy))
    if (stands[0].strategy_commit is None) != (stands[1].strategy_commit is None):
        return ('a strategy revision was given for one stand only — both stands name one, or '
                'neither'), stands[0], stands[1]
    return '', stands[0], stands[1]

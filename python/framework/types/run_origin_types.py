"""
FiniexTestingIDE - Run Origin & Code Identity Types (#551)

What a run header says about WHERE a run came from and WHICH code it ran. Pydantic, because both
travel inside `RunHeader`, which is serialised into every run's `header.json`.

Two questions, deliberately two models. The origin says who or what started the run, on whose
behalf and on which installation — the identity a write surface will need before it can exist.
The code identity says which code ran: this repository's state, the state of every other
repository a strategy was loaded from, and one entry per component the run resolved. A run that
records only this repository's commit cannot say which STRATEGY ran, because a strategy may live
in a repository this one ignores.

The code stand is the ledger's short form of the code identity: what one session's row keeps of it,
so that two sessions of a deployment can be compared without opening their headers.
"""

from enum import StrEnum
from pathlib import PurePosixPath
from typing import Dict, Iterable, List, Optional, Tuple

from pydantic import Field

from python.framework.types.served_model import ServedModel


class RunChannel(StrEnum):
    """
    How a run was started — DECLARED by the entry point, never inferred.

    Detecting pytest from the environment would be a heuristic, and a heuristic in a provenance
    field is a guess recorded as a fact. So every entry point states its channel, and whatever
    constructs a run in code without stating one is `DIRECT`.
    """
    CLI = 'cli'
    SWEEP = 'sweep'
    DIRECT = 'direct'
    API = 'api'

    def label(self) -> str:
        """
        What a screen shows for this channel.

        Returns:
            A few words
        """
        return RUN_CHANNEL_LABELS[self]


RUN_CHANNEL_LABELS: Dict[RunChannel, str] = {
    RunChannel.CLI: 'Command line',
    RunChannel.SWEEP: 'Sweep',
    RunChannel.DIRECT: 'Direct call',
    RunChannel.API: 'API',
}

# The console operator — a principal of its own, and never an account the API can bind a token to.
OPERATOR_PRINCIPAL = 'operator'
# The client that is not a token: somebody at the terminal.
CONSOLE_CLIENT = 'console'


class RunOrigin(ServedModel):
    """Who or what started a run, for whom, and where (#551)."""

    channel: RunChannel
    """How it was started. The entry point declares it; it is never worked out afterwards."""

    client: str
    """
    The caller's name. Here the one who started the run: `console` at a terminal, otherwise the API
    consumer a token belongs to.
    """

    principal: str
    """
    On whose behalf it was started. `operator` is the console's own principal; otherwise it is
    the account a token acts for, which may be a person or a service.
    """

    host: str
    """
    The installation it was started on. It is an identity minted once per installation, `h_`
    and six characters, and neither a machine's name nor its address.
    """

    allow_dirty: bool = False
    """
    Whether real orders were explicitly allowed from code that was not committed. Recorded because
    an override nobody can see afterwards is not one.
    """

    first_start: bool = False
    """
    Whether the session was declared the bot's first start. It is the one way a session trading real
    money starts without a carry-over to continue.
    """

    accept_composite_change: Optional[str] = None
    """
    The composite whose holdings the start was allowed to continue under a changed configuration.
    The key as it was typed; the session's own record says whether it let anything through.
    """

    book_closed_externally: List[str] = []
    """
    The position notes the start was told were closed outside the bot. The ids as they were typed,
    empty when none was given; the session's trades say which of them it booked.
    """


class RepositoryState(ServedModel):
    """One repository's contribution to a run's code (#551)."""

    # Captured as the absolute top-level directory; the header's route turns it into the name below
    root: str
    """
    The folder of the repository. `.` is the application's own; one inside it is named by its path
    there, one outside by its folder's name. Where a component lies in no repository, the folder it was
    loaded from stands here.
    """

    in_repository: Optional[bool] = True
    """
    Whether the code's folder is under version control. False also where the repository around it ignores the
    folder, because no commit can hold it then. Null where version control gave no answer.
    """

    commit: Optional[str] = None
    """The commit the repository was at. Null where it is unknown."""

    branch: Optional[str] = None
    """
    The branch that was checked out. Read together with the commit when the run started, so the two
    belong together. Null where it is unknown.
    """

    dirty: bool = False
    """
    Whether the repository's files differed from its commit. New files count too, and so does a file that version
    control was told not to look at.
    """

    uncommitted_count: int = 0
    """How many uncommitted changes there were."""

    changes: List[str] = Field(default_factory=list)
    """
    The first of the uncommitted changes, one line each. A line is a two-character status and the
    path; `uncommitted_count` says how many there were in all.
    """

    diff_hash: Optional[str] = None
    """
    A hash over the content of every changed file. The same changes give the same hash on any machine.
    Null where nothing was changed, and where the state is unknown.
    """

    patch_ref: Optional[str] = None
    """
    Where the patch that restores the uncommitted changes was kept. Relative to the repository's
    folder. Null where none was kept.
    """

    patch_excluded: List[str] = Field(default_factory=list)
    """
    The changed files left out of the patch on purpose. They are credential files: their content is
    never copied, and `diff_hash` says only that they changed.
    """

    restorable: bool = False
    """
    Whether the repository's code can be put back exactly. True for a clean commit, and for uncommitted
    changes whose complete patch was kept.
    """

    commit_subject: Optional[str] = None
    """
    The first line of the commit's message. Only a session of a deployment reads it; null on every
    other run, and where it could not be read.
    """

    recent_commits: Optional[List[str]] = None
    """
    The last commits up to this one, newest first. Each is the first 12 characters of its hash. A
    shallow clone lists only the commits it holds, so one missing here may still be an older one. Null
    where they were not read.
    """

    def is_committed(self) -> bool:
        """
        Whether this repository's code is exactly one known commit.

        Returns:
            False when the tree is dirty, lies in no repository, or git could not read it
        """
        return not self.dirty and self.in_repository is True and self.commit is not None


class ComponentRole(StrEnum):
    """What a resolved component is in the run — the closed vocabulary both writer and reader use."""
    DECISION = 'decision'
    WORKER = 'worker'

    def label(self) -> str:
        """
        The words a screen shows for the value.

        Returns:
            The label
        """
        return COMPONENT_ROLE_LABELS[self]


COMPONENT_ROLE_LABELS: Dict[ComponentRole, str] = {
    ComponentRole.DECISION: 'Decision logic',
    ComponentRole.WORKER: 'Worker',
}


class ComponentIdentity(ServedModel):
    """One component the run resolved — a decision logic or a worker instance (#551)."""

    role: ComponentRole
    """What the component is in the strategy."""

    name: str
    """
    The name of what the row describes. For a worker it is the name of its instance in the strategy,
    for a decision logic its type.
    """

    type: str
    """
    The type the configuration named. `CORE/` and a name for a component that comes with the
    application, otherwise the path of its file.
    """

    version: str = ''
    """
    Which version it says it is. For a component it is what its author declares, so it can stay the
    same while the code changes; empty where none is declared.
    """

    source_path: Optional[str] = None
    """
    The file the component was loaded from. Relative to its repository. Null where the component could
    not be found.
    """

    repository: Optional[str] = None
    """
    The repository the code belongs to, by its folder. Null where the component lies in none, and
    where it could not be found or read.
    """

    package_digest: Optional[str] = None
    """
    A hash over the files of the component's package. Two runs with the same hash ran the same files,
    committed or not. Null for a component that comes with the application, and where the files could
    not be read.
    """


class CodeIdentity(ServedModel):
    """Which code a run ran, captured at its START (#551)."""

    framework: Optional[RepositoryState] = None
    """The application's own repository. Null where it was not recorded."""

    repositories: List[RepositoryState] = Field(default_factory=list)
    """
    The repositories the code came from. In a run header the application's own is not among them: it
    stands under `framework`.
    """

    components: List[ComponentIdentity] = Field(default_factory=list)
    """The decision logics and workers of the strategy, one entry each."""

    def is_dirty(self) -> bool:
        """
        Whether the code that ran cannot be reproduced from commits alone.

        An UNKNOWN framework state counts: when git could not answer, nothing says the tree was
        clean, and a guard reading "not dirty" there would pass exactly the run it exists to stop.

        Returns:
            True when any repository is uncommitted, unversioned or could not be read
        """
        if self.framework is None:
            return True
        states = [self.framework] + list(self.repositories)
        return any(not state.is_committed() for state in states)

    def labelled_commits(self) -> List[Tuple[str, Optional[str]]]:
        """
        Each repository's commit under the word a reader knows it by.

        Returns:
            Label and commit per repository, this repository first; the commit is None where it is
            unknown
        """
        labels = repository_labels(state.root for state in self.repositories)
        framework_commit = self.framework.commit if self.framework is not None else None
        return [(FRAMEWORK_REPOSITORY, framework_commit),
                *((labels[state.root], state.commit) for state in self.repositories)]


# How a code stand names THIS repository. Its root says nothing: a deploy starts the next session
# from a new code tree, and the same repository would read as another one.
FRAMEWORK_REPOSITORY = 'framework'


def repository_labels(repositories: Iterable[str]) -> Dict[str, str]:
    """
    The word a reader knows each repository by.

    Args:
        repositories: The names a code stand gives them, this repository's among them or not

    Returns:
        Name → label: `framework`; `strategy` when one other repository is in view; `strategy` and
        its directory's name when several are. Never the whole root: it says nothing on another
        machine, and no path of the machine a run ran on is served
    """
    others = {name for name in repositories if name != FRAMEWORK_REPOSITORY}
    labels = {FRAMEWORK_REPOSITORY: FRAMEWORK_REPOSITORY}
    for name in others:
        labels[name] = ('strategy' if len(others) == 1
                        else f'strategy {PurePosixPath(name).name}')
    return labels


class RepositoryStand(ServedModel):
    """
    One repository's code as a session started on it, the way a ledger row keeps it (#559).

    Args:
        repository: `framework` for this repository, the root for any other one
        commit: A 12-character prefix of the commit where the history was read, the recorded short
            hash where it was not; two lengths of one commit, so a reader compares them by shared
            prefix. None when it could not be read, which is never the same as another stand
        dirty: Whether this is anything but exactly one known commit: uncommitted changes, no
            repository, or a state nobody could read
        diff_hash: The digest of what the working tree adds to the commit, None on a clean tree
        subject: The commit's subject line, None where it was not read
        recent_commits: The last commits on the first-parent line, newest first, None where they
            were not read. The position of an older commit in this list is how far the code moved
    """
    repository: str
    commit: Optional[str] = None
    dirty: bool
    diff_hash: Optional[str] = None
    subject: Optional[str] = None
    recent_commits: Optional[List[str]] = None


class CodeStand(ServedModel):
    """
    Which code a session started on, per repository: the ledger's `code_stand` (#559).

    Args:
        repositories: This repository first, then every other repository a component came from
    """
    repositories: List[RepositoryStand] = Field(default_factory=list)

    def is_unread(self) -> bool:
        """
        Whether this stand names nothing, because nobody could read the session's code identity.

        Returns:
            True for this repository alone with no commit, which is what such a session records;
            its other repositories are then unknown, not absent
        """
        return len(self.repositories) == 1 and self.repositories[0].commit is None

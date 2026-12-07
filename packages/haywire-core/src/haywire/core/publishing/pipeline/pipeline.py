"""``SharePipeline`` — the stateful engine behind every share caller.

Later steps consume earlier steps' outputs: drift resolution precedes docs, the
bumped version feeds both the docs render and the marketstall entry, and the
final commit's file list is the union of every step's writes. A stateful object
keeps that sequencing in one place instead of re-derived by each caller, and
maps onto the wizard's linear resumable stepper.

Each step is a check/plan call that mutates nothing plus an apply call that
does.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from haywire.core.publishing.barn import barn_library_dirs
from haywire.core.publishing.marketstall import MarketstallWriteResult
from haywire.core.publishing.pipeline.errors import PipelineStateError, PreconditionsError
from haywire.core.publishing.pipeline.fixes import _PRECONDITION_FIXES
from haywire.core.publishing.pipeline.results import (
    BumpResult,
    CommitPlan,
    CommitResult,
    DocsResult,
    DriftReport,
    FrameworkPlan,
    PreconditionsReport,
    PushResult,
    ShareDecisions,
    VersionPlan,
)
from haywire.core.publishing.pipeline.steps import commit as steps_commit
from haywire.core.publishing.pipeline.steps import dependencies as steps_dependencies
from haywire.core.publishing.pipeline.steps import detect as steps_detect
from haywire.core.publishing.pipeline.steps import docs as steps_docs
from haywire.core.publishing.pipeline.steps import framework as steps_framework
from haywire.core.publishing.pipeline.steps import preconditions as steps_preconditions
from haywire.core.publishing.pipeline.steps import push as steps_push
from haywire.core.publishing.pipeline.steps import rollback as steps_rollback
from haywire.core.publishing.pipeline.steps import version as steps_version
from haywire.core.publishing.pipeline.steps.preconditions import GIT_INSTALL_HINT  # noqa: F401
from haywire.core.publishing.pipeline.versions import plan_versions


class SharePipeline:
    """Drives one project's publish, one step at a time.

    The steps run in this order, each a read-only check or plan call before
    the apply call that writes: preconditions, dependency drift, dependency
    decisions (:meth:`apply_all`), the lockstep version bump, docs, the
    marketstall rebuild, then the push verified with a dry run, the commit
    and tag, and the push. A caller collects every decision before the first
    write, so a run abandoned before :meth:`apply_all` leaves the tree as it
    found it.

    A failure has one of three outcomes, and a caller reports the true one:
    a failed precondition wrote nothing; a failed write before the commit is
    undone by :meth:`rollback`, which is safe because the preconditions
    required a clean tree; once the commit exists (a failed tag or push) it
    stays, and :meth:`resume_release` finishes the release.

    Preconditions refuse a detached ``HEAD`` and any branch but the remote's
    default branch, with no bypass. With :attr:`pr_mode` the release commit
    goes to a ``release/v<version>`` branch instead, which any branch at the
    default branch's tip may start.

    Args:
        repo_root: The project root — the uv workspace root holding ``barn/``,
            ``marketstall.toml``, and the git repo.
    """

    def __init__(self, repo_root: Path) -> None:
        self.repo_root = Path(repo_root)
        # Accumulated write set. Every apply step appends the files it wrote;
        # step 5 stages exactly this list (plus any barn files the user opted
        # in) and never uses `git add -A`.
        self.written: list[Path] = []
        self.remote_url: str | None = None
        # Set when the author chose to publish a library WITHOUT declaring
        # something its source imports. Narrow on purpose: an undeclared import
        # is the one dependency state that breaks a consumer's install, so it
        # is the one with no defensible default. Unused declarations, lagging
        # floors and pin choices all have safe defaults and need no
        # acknowledgement.
        #
        # Only the Share editor can set this, because only it can offer the
        # choice ("leave undeclared" on the Review screen). The CLI declares
        # every detected import instead — unambiguously correct, and it never
        # reaches the state this flag records. An earlier docstring claimed
        # `--yes` "refuses" on this; it never did, and there is no --yes now.
        self.undeclared_acknowledged = False
        self.version: str | None = None
        #: True when the owner asserts this publish creates the PyPI project(s);
        #: preflight then requires every name to be absent from PyPI instead of present.
        self.first_release = False
        #: True when the release goes to a ``release/v<X>`` branch for a PR, not to the
        #: current branch: no tag is made and only the branch is pushed.
        self.pr_mode = False
        #: The branch a PR-mode run started on, set when it switches to the release branch.
        self.start_branch: str | None = None
        #: Library names already on PyPI, set by preflight when it checked PyPI.
        self.pypi_existing: list[str] = []
        #: Library names PyPI answered 404 for, set by preflight when it checked PyPI.
        self.pypi_new: list[str] = []

    # ── Step 1: preconditions ────────────────────────────────────────────────

    def check_preconditions(self) -> PreconditionsReport:
        """Verify everything needed to publish, stopping at the first failure."""
        return steps_preconditions.check(self)

    def require_preconditions(self) -> PreconditionsReport:
        """:meth:`check_preconditions`, raising :class:`PreconditionsError` on failure."""
        report = self.check_preconditions()
        if not report.ok:
            raise PreconditionsError(report.failures)
        return report

    def apply_precondition_fix(self, fix_id: str, **kwargs: str) -> None:
        """Perform the repair named by a PreconditionFailure's ``fix_id``.

        Raises ShareError on failure. Callers re-run check_preconditions()
        afterwards rather than trusting this to have made the project
        publishable — a repair fixes one fault, not the report.
        """
        handler = _PRECONDITION_FIXES.get(fix_id)
        if handler is None:
            raise PipelineStateError(f"Unknown fix_id: {fix_id!r}")
        handler(self, **kwargs)

    def rollback(self) -> None:
        """Revert every write this run made.

        Safe because step 1 guaranteed a clean tree before anything was written. See
        steps/rollback.py.
        """
        steps_rollback.revert_working_tree(self)

    def record(self, paths: list[Path]) -> list[Path]:
        """Append *paths* to the accumulated write set, de-duplicated, and return them.

        Public to the step modules in ``steps/`` — they call this to register
        what they wrote. Not part of the CLI/wizard surface: callers drive the
        pipeline through the step methods and read ``written``.

        Step 5 stages exactly ``self.written``, so a duplicate would make the
        commit preview lie about how many files changed.
        """
        for path in paths:
            if path not in self.written:
                self.written.append(path)
        return paths

    # ── Step 2: detect (pure) ────────────────────────────────────────────────

    def check_drift(self) -> DriftReport:
        """Report every barn library's dependency findings. Writes nothing."""
        return steps_detect.check(self)

    def acknowledge_undeclared(self) -> None:
        """Record that the author is publishing a knowingly-undeclared import."""
        self.undeclared_acknowledged = True

    def _barn_library_dirs(self) -> list[Path]:
        """Every ``barn/*`` directory holding a pyproject.toml, sorted."""
        return barn_library_dirs(self.repo_root)

    # ── Steps 2b–2e: the dependency writes ───────────────────────────────────
    #
    # Each apply touches only the entries it owns; see steps/dependencies.py
    # for why that is a correctness property and not a style choice.

    def plan_framework(self) -> FrameworkPlan:
        """The framework requirement on offer: keep, raise, or compatible."""
        return steps_framework.plan(self)

    def apply_framework(self, specifier: str) -> list[Path]:
        """Write *specifier* as the haywire-core floor in every barn library."""
        return steps_dependencies.apply_framework(self, specifier)

    def apply_removals(self, removals: dict[Path, list[str]]) -> list[Path]:
        """Drop declarations the source no longer imports, per library."""
        return steps_dependencies.apply_removals(self, removals)

    def apply_additions(self, pyproject_entries: dict[Path, list[str]]) -> list[Path]:
        """Declare imports the pyproject omits, using the author's chosen pins."""
        return steps_dependencies.apply_additions(self, pyproject_entries)

    def apply_linked_registrations(self, registrations: dict[Path, list[str]]) -> list[Path]:
        """Register imported haywire libraries in ``haybale.toml``'s ``linked_libraries``.

        Applied without asking — every entry is provably true and constrains
        nothing. Callers report it rather than offering it.
        """
        return steps_dependencies.apply_linked_registrations(self, registrations)

    def apply_floors(self, floors: dict[Path, list[str]]) -> list[Path]:
        """Rewrite the declared floors the author chose to change."""
        return steps_dependencies.apply_floors(self, floors)

    def apply_all(self, decisions: ShareDecisions) -> list[Path]:
        """Write every dependency answer in one pass. Returns the write set.

        The collect-then-apply-once entry point: a caller assembles a
        :class:`ShareDecisions` (free — nothing is written while the author
        revises), then calls this once. Five writing steps become one, so a
        flow abandoned before this point leaves the tree untouched and a
        failure here has a single region to revert.

        The ORDER is load-bearing and matches what the incremental path did:
        ``framework`` first, because :func:`plan_framework` must read the
        author's actual prior declaration — when the framework write ran after
        the other dependency writes, "keep the current declaration" computed
        from a value another step had already rewritten, and the recommended
        option silently raised the floor. Registrations follow immediately, at
        the first writing step, so they land exactly once.

        Each apply is skipped when its mapping is empty, so this makes no
        subprocess calls and no writes for a decision set that changes nothing.
        """
        written: list[Path] = []
        if decisions.framework is not None:
            written += self.apply_framework(decisions.framework)
        if decisions.registrations:
            written += self.apply_linked_registrations(decisions.registrations)
        if decisions.removals:
            written += self.apply_removals(decisions.removals)
        if decisions.additions:
            written += self.apply_additions(decisions.additions)
        if decisions.floors:
            written += self.apply_floors(decisions.floors)
        if decisions.undeclared_acknowledged:
            self.acknowledge_undeclared()
        return written

    # ── Step 3: version bump (lockstep) ──────────────────────────────────────

    def plan_version(self) -> VersionPlan:
        """The current lockstep state plus the bumps available from it."""
        return plan_versions(self.repo_root)

    def check_tag_available(self, version: str) -> None:
        """Raise TagCollisionError if the version tag already exists."""
        steps_version.check_tag_available(self, version)

    def apply_bump(self, spec: str) -> BumpResult:
        """Write the new version to every barn library and refresh the lock."""
        return steps_version.apply_bump(self, spec)

    # ── Step 4: regenerate docs ──────────────────────────────────────────────

    def docs_command(self, json_path: Path | None = None) -> list[str]:
        """The `haywire docs --all` argv this step will run."""
        return steps_docs.command(self, json_path)

    async def apply_docs(self, on_output: Callable[[str], None] | None = None) -> DocsResult:
        """Regenerate every library's docs in a subprocess."""
        return await steps_docs.apply(self, on_output)

    def docs_write_set(self) -> list[Path]:
        """Every doc file the generator may have written."""
        return steps_docs.write_set(self)

    # ── Step 5: marketstall + commit + tag ───────────────────────────────────

    def apply_marketstall(self) -> MarketstallWriteResult:
        """Rebuild ``marketstall.toml`` from every ``barn/*`` library."""
        return steps_commit.apply_marketstall(self)

    def plan_commit(self, *, message: str | None = None) -> CommitPlan:
        """Preview exactly what would be staged, committed, and tagged."""
        return steps_commit.plan(self, message=message)

    def current_branch(self) -> str | None:
        """The current branch name, or ``None`` when HEAD is detached."""
        return steps_push.current_branch(self)

    def push_command(self) -> list[str]:
        """The push argv, also shown verbatim in error panels for manual retry."""
        return steps_push.command(self)

    def verify_push_allowed(self) -> None:
        """``git push --dry-run`` — verify the remote will accept this push."""
        steps_push.verify_allowed(self)

    def apply_commit(self, plan: CommitPlan) -> CommitResult:
        """Stage exactly ``plan.files``, commit, then tag."""
        return steps_commit.apply(self, plan)

    # ── Step 6: push ─────────────────────────────────────────────────────────

    async def apply_push(self, on_output: Callable[[str], None] | None = None) -> PushResult:
        """Push the commit and tag to ``origin``, for all callers."""
        return await steps_push.apply(self, on_output)

    async def resume_release(self, on_output: Callable[[str], None] | None = None) -> PushResult:
        """Finish a release that was committed but not pushed. Never bumps."""
        return await steps_push.resume(self, on_output)

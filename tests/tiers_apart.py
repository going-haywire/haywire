"""Stop a ``--dist worksteal`` run that holds browser tests and others in one call.

The browser-last sort in ``tests/conftest.py`` keeps async tests ahead of the first Playwright
test in each process (``tests/README.md``, *Browser tests run last*). Under ``worksteal`` an
idle xdist worker takes tests from another worker's queue, so a worker that has run browser
tests can still be handed async ones, which then fail with "Cannot run the event loop while
another loop is running". :class:`TiersApart` stops such a run before any test runs and says
to run the two tiers in separate calls. A serial run, or a run of one tier, is untouched.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from xdist.workermanage import WorkerController  # type: ignore[import-untyped]

_DIST_KEY = "haywire_dist"

MESSAGE = (
    "the browser tier and the rest cannot share a --dist worksteal run; "
    "run them in separate calls:\n"
    '  uv run pytest -m "not browser and not perf" -n 4 --dist worksteal -q\n'
    "  uv run pytest -m browser -n 4 --dist worksteal -q\n"
    "(tests/README.md, Parallelism)\n"
)


class TiersApart:
    """A plugin that refuses a ``worksteal`` run whose selection mixes the two tiers.

    The test is the ``browser`` marker on the items left after ``-m`` and ``-k``, so the
    selection counts however it was made: a marker expression, paths or node ids.

    Example::

        config.pluginmanager.register(TiersApart(), "tiers-apart")
    """

    @pytest.hookimpl(optionalhook=True)
    def pytest_configure_node(self, node: WorkerController) -> None:
        """Hand the controller's ``--dist`` to the worker, which sees ``dist == "no"`` itself."""
        node.workerinput[_DIST_KEY] = node.config.getoption("dist")

    @pytest.hookimpl(trylast=True)
    def pytest_collection_modifyitems(
        self, session: pytest.Session, config: pytest.Config, items: list[pytest.Item]
    ) -> None:
        """Empty a worker's collection and ask xdist to stop when the tiers are mixed.

        The controller collects nothing, so the check runs in each worker, after the
        deselection. An emptied collection gives the scheduler no test to send, and
        ``session.shouldstop`` reaches the controller with the worker's end of session:
        xdist ends the run with it as one ``Interrupted`` line, however many workers report it.
        """
        workerinput = getattr(config, "workerinput", None)
        if workerinput is None or workerinput.get(_DIST_KEY) != "worksteal":
            return
        browser = {"browser" in item.keywords for item in items}
        if browser == {True, False}:
            session.shouldstop = MESSAGE
            items.clear()

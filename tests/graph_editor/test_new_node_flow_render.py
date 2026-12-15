"""The New Node wizard's four panels render, in a simulated page.

The state machine is covered by ``test_new_node_flow.py``; this checks that each step's panel
draws the facts it is there for: the templates, the file to write, the key to register, and on a
failed registration the file that stays.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from haywire.core.authoring import RegistrationOutcome
from tests.graph_editor import test_new_node_flow as flow_tests

# The authoring fixtures and the flow builder, shared with the state-machine tests.
packages = flow_tests.packages
dst_identity = flow_tests.dst_identity
dst_library = flow_tests.dst_library
src_modules = flow_tests.src_modules
target = flow_tests.target
env = flow_tests.env

pytestmark = pytest.mark.unit


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def user() -> AsyncGenerator[User, None]:
    async with user_simulation() as u:
        yield u


async def _open(user: User, env, **kwargs):
    from haybale_graph_editor._new_node_flow import show_new_node_flow

    captured = {}

    @ui.page("/")
    def page() -> None:
        captured["flow"] = show_new_node_flow(flow_tests.new_flow(env, **kwargs))

    await user.open("/")
    return captured["flow"]


@pytest.mark.anyio
async def test_the_source_step_lists_templates(user: User, env) -> None:
    await _open(user, env)
    await user.should_see("Template-ish")


@pytest.mark.anyio
async def test_the_details_step_shows_the_file_name(user: User, env) -> None:
    await _open(user, env, source_cls=env["single"])
    await user.should_see("nodes/single_copy.py")


@pytest.mark.anyio
async def test_the_plan_step_shows_the_key_to_register(user: User, env) -> None:
    flow = await _open(user, env, source_cls=env["single"])
    await flow.advance_from_details()
    with user:
        flow.on_render()
    await user.should_see("dst:node:SingleCopy")


@pytest.mark.anyio
async def test_the_result_step_shows_the_registered_key(user: User, env) -> None:
    flow = await _open(user, env, source_cls=env["single"])
    await flow.advance_from_details()
    flow.outcome = RegistrationOutcome(status="added", registry_key="dst:node:SingleCopy")
    flow.step = "result"
    with user:
        flow.on_render()
    await user.should_see("dst:node:SingleCopy")
    await user.should_not_see(str(flow.plan.path))


@pytest.mark.anyio
async def test_a_timed_out_result_shows_the_file_it_wrote(user: User, env) -> None:
    """The file stays on disk, so the result names it for the user to fix."""
    flow = await _open(user, env, source_cls=env["single"])
    await flow.advance_from_details()
    flow.outcome = RegistrationOutcome(status="timeout")
    flow.step = "result"
    with user:
        flow.on_render()
    await user.should_see(str(flow.plan.path))

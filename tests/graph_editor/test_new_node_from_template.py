"""A node made from a Node template through the New Node flow.

The flow's steps are covered by ``test_new_node_flow.py`` over fixture classes; this runs them
from a real template, as the wizard lists it, into the session's node registry.
"""

from __future__ import annotations

import time

import pytest

from haywire.core.errors.ledger import ErrorLedger
from haywire.core.node.factory import NodeFactory
from haywire.core.registry.base import FileChangeEvent, FileEventType
from tests.conftest import make_node
from tests.graph_editor import test_new_node_flow as flow_tests

# The authoring fixtures, shared with the state-machine tests.
packages = flow_tests.packages
dst_identity = flow_tests.dst_identity
dst_library = flow_tests.dst_library
target = flow_tests.target

pytestmark = pytest.mark.integration


@pytest.fixture
def anyio_backend() -> str:
    """`anyio`'s backend parametrization. The repo runs asyncio only."""
    return "asyncio"


def _ports(wrapper) -> set[tuple[str, object, object]]:
    return {(port.id, port.port_type, port.data.type_cls) for port in wrapper.node.ports.values()}


@pytest.mark.anyio
@pytest.mark.parametrize(
    "template_key",
    [
        "haywire-core:node:DataNodeTemplate",
        "haywire-core:node:ControlNodeTemplate",
        "haybale-core:node:EmitterNodeTemplate",
    ],
)
async def test_a_node_made_from_a_template_has_the_templates_ports(
    library_system, graph_with_library_system, target, dst_library, anyio_backend, template_key
):
    from haybale_graph_editor._new_node_flow import NewNodeFlow

    factory = library_system.injector.get(NodeFactory)
    registry = factory.node_registry
    flow = NewNodeFlow(
        host=flow_tests.Host(),
        targets=[target],
        libraries=flow_tests.Libraries(dst_library),
        registry=registry,
        ledger=ErrorLedger(),
        templates=factory.list_templates(),
        resolve=registry.get,
        timeout_s=30.0,
    )
    row = next(info for _group, info in flow.source_rows() if info.identity.registry_key == template_key)
    assert flow.pick(row)
    await flow.advance_from_source()
    await flow.advance_from_details()
    plan = flow.plan
    assert plan is not None, flow.error
    thread = flow_tests.watch_for(registry, dst_library.identity, plan)
    try:
        await flow.advance_from_planned()
        thread.join()
        assert flow.succeeded, flow.outcome
        assert flow.outcome is not None
        assert flow.outcome.registry_key is not None

        made = make_node(graph_with_library_system, flow.outcome.registry_key)
        template = make_node(graph_with_library_system, template_key)
        assert _ports(made)
        assert _ports(made) == _ports(template)
    finally:
        thread.join()
        plan.path.unlink(missing_ok=True)
        registry.event_dispatcher(
            FileChangeEvent(str(plan.path), FileEventType.DELETED, dst_library.identity, time.time())
        )

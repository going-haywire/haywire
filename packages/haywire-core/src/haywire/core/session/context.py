# packages/haywire-core/src/haywire/core/session/context.py
from __future__ import annotations

from typing import TYPE_CHECKING, Any

from haywire.core.access import AccessTier, LevelMode, resolve_tier
from haywire.core.signals import Signal, SignalSource, signal_field
from haywire.core.signals.descriptor import _seed_signal_fields

if TYPE_CHECKING:
    from haywire.core.library.info import LibraryInfo
    from haywire.core.session.protocols import IAppState
    from haywire.core.session.session import Session
    from haywire.core.state.data_namespace import AppDataNamespace, SessionDataNamespace
    from haywire.ui.keymap import Keymap


class SessionContext(SignalSource):
    """Per-session context: holds signal fields that scoped editors and panels subscribe to.

    It also holds typed proxies into the app's library state.

    Reading: bare attribute access — ``ctx.active_file``.
    Writing: bare attribute access — ``ctx.active_file = new_path``.
    Identity-equal writes are no-ops.

    Plain fields (session_id, app, session, app_data, data, principal,
    from_loopback) are not reactive.

    ``ctx.data`` is a typed proxy for ``SessionState`` lookups, scoped
    to this session;
    ``ctx.app_data`` is the matching proxy for app-global ``AppState`` lookups.

    Subscribing: reference the class-level active-* field as the signal type::

        @redraw_on(SessionContext.active_file)
        def _on(self, ctx, signal): ...

    """

    # --- Plain fields (non-reactive) ---
    session_id: str
    app: IAppState
    session: Session  # set by Session.__init__ immediately after construction
    """The session this context belongs to; publish through it: `ctx.session.publish(signal)`.

    A signal whose class sets `cross_session` reaches every session, this one
    included; any other reaches this session's handlers only, in the order they
    subscribed, each one's error kept from the others.
    """
    app_data: AppDataNamespace
    """The app-wide `AppState` instances, by class: `ctx.app_data[Cls]`.

    Raises `KeyError` when `Cls` is not a registered `AppState` of an enabled
    library; `ctx.app_data.get(Cls)` returns `None` instead. Each lookup is live:
    after a reload of the class it returns the new instance, so look it up where
    you use it rather than keeping it.
    """
    data: SessionDataNamespace
    """This session's `SessionState` instances, by class: `ctx.data[Cls]`.

    Raises `KeyError` like `app_data`; `ctx.data.get(Cls)` returns `None`
    instead. `ExecutionContext` has no `data`: a graph runs for the whole app,
    not for one session.
    """
    principal: str | None  # set by the studio page handler; None when auth is off
    # Whether this session's page request came from this machine (ADR 0027,
    # *Sessions from this machine*). Set by the studio page handler; False for
    # every session it did not set, so a library gating on it fails closed.
    from_loopback: bool

    # --- Signal fields ---
    active_file: Any | None = signal_field(None)
    active_library: LibraryInfo | None = signal_field(None)
    active_component: str | None = signal_field(None)
    """The registry-key string of the component whose node is currently selected"""

    active_workbench_theme_key: str | None = signal_field(None)
    active_node_theme_key: str | None = signal_field(None)

    # Whether this session shows developer affordances — the ones that expose
    # the studio's own implementation rather than the user's graph, such as a
    # settings row's "open this bag's source" menu entry. Per SESSION, not per
    # user or per install: it is a view mode someone turns on to look at how
    # something is built and off again, the same shape as the active-* fields
    # above, so a second tab is unaffected and nothing persists.
    #
    # A signal field so a panel can redraw when it flips (@redraw_on) — the
    # affordances it gates are built during draw(), so a plain attribute would
    # only take effect at the next unrelated redraw.
    #
    # NOT an authorization boundary. It gates visibility of an affordance, not
    # permission to use it: opening a component's source still goes through the
    # editor's own access checks, and ComponentSourceEditor refuses to write a
    # non-editable library regardless of this flag. Do not gate anything on it
    # that a session must not be able to do.
    developer_mode: bool = signal_field(False)

    # The editor binding that receives key commands, as its ``editor_binding_id``;
    # set from the browser on pointer-down. Per session: each tab points at its
    # own editor. ``None`` until the first pointer-down lands in an editor.
    target_binding_id: str | None = signal_field(None)

    # This session's keymap, filtered by the principal's tier; set by the AppShell.
    # Per session, not app-wide, because the tier filter is per principal.
    keymap: Keymap | None = signal_field(None)

    level_mode: LevelMode = signal_field(LevelMode.VIEW)
    """The level mode of the level on screen in this session, as last claimed."""

    def __init__(self, session_id: str, app: IAppState) -> None:
        # Lazy import: state.data_namespace transitively imports state.base,
        # which imports session.signals (for SignalSource). Importing it at
        # module top would close the cycle: session.signals → session.context
        # → state.data_namespace → state.base → session.signals.
        from haywire.core.state.data_namespace import AppDataNamespace, SessionDataNamespace

        self.session_id = session_id
        self.app = app
        self.app_data = AppDataNamespace(app.library_state_container)
        self.data = SessionDataNamespace(app.library_state_container, session_id)
        # None means "authentication is not in play for this session" — the
        # access provider then answers ADMIN. The studio's page handler sets this from
        # the verified cookie when authentication is enabled.
        self.principal = None
        self.from_loopback = False

        # Plain attributes set above; signal fields seeded below, so a signal-field
        # initializer can read from self.app_data or similar.
        _seed_signal_fields(self)
        # `session` is set by Session.__init__ after this constructor returns.

    def _signal_emit(self, signal: Signal) -> None:
        """Forward signal to the owning Session's bus.

        Implements SignalSource for SessionContext. self.session is set
        by Session.__init__ before SessionContext is used.
        """
        self.session.publish(signal)

    # ------------------------------------------------------------------
    # Access (ADR 0027)
    # ------------------------------------------------------------------

    def can_access(self, required: AccessTier) -> bool:
        """Whether this session's principal currently holds at least ``required``.

        Reads live authority through the access provider on every call, not a
        tier stamped at login, so removing or demoting a principal takes effect
        on their next action with no eviction and no re-login. Use this when the
        tier arrives as data (e.g. ``editor.class_identity.requires``); use
        :meth:`can_view` / :meth:`can_edit` / :meth:`can_admin` when it is literal.
        """
        return resolve_tier(self.principal).satisfies(required)

    def can_view(self) -> bool:
        """True whenever the principal holds any tier at all — the lowest gate.

        This is an authorization check, not an authentication one: it presumes
        identity was already established at the ASGI gate. With authentication
        disabled (no access provider installed, the state of every existing install)
        this is always True, including for ``principal is None``.
        """
        return self.can_access(AccessTier.VIEW)

    def can_edit(self) -> bool:
        """True for ``edit`` and ``admin``. Gates every mutating affordance."""
        return self.can_access(AccessTier.EDIT)

    def can_admin(self) -> bool:
        """True for ``admin`` only. Gates roster management and destructive tools."""
        return self.can_access(AccessTier.ADMIN)

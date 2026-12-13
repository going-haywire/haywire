from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from fastapi import Request
from nicegui import app, ui

# Core imports
from haywire.core.di.config import create_library_system_service
from haywire.core.di.context import get_settings_registry, set_workspace_root
from haywire.core.errors.ledger import get_error_ledger
from haywire.core.farmhand.activity import get_activity_tracker
from haywire.core.host import HostStore
from haywire.core.settings.value import SettingValue
from haywire.core.signals import ErrorLogged, FarmhandActivity, PresenceChanged, VolumesChanged
from haywire.core.volumes import VolumeStore, get_volume_store
from haywire.core.volumes.settings import EXAMPLES_LOCATION_KEY

# UI imports
from haywire.ui.console_bridge import get_stdout_tee
from haywire.ui.extends.codemirror import register_code_intelligence_render_endpoint
from haywire_studio.auth.gate import PRINCIPAL_SCOPE_KEY
from haywire_studio.error_hooks import ErrorHooks
from haywire_studio.network.ip_filter import is_loopback_request
from haywire_studio.security.document import SecurityDocument

from .code_intelligence import register_code_intelligence_endpoints

if TYPE_CHECKING:
    from haywire.core.session.session import Session
    from haywire.ui.app.shell import AppShell

logger = logging.getLogger(__name__)


class HaywireApp:
    """Main Haywire application.

    Constructs shared services (library system, session manager, workspace manager)
    and registers per-session UI shells.  Graph/haystack lifecycle is delegated
    to HaystackState (accessed via ctx.app_data[HaystackState]).
    """

    def __init__(self, workspace_root: str | None = None):
        self.workspace_root = workspace_root or os.getcwd()
        set_workspace_root(self.workspace_root)
        logger.info(f"Haywire workspace: {self.workspace_root}")

        register_code_intelligence_endpoints()
        register_code_intelligence_render_endpoint()

        self.setup_library_system()
        self.setup_shared_services()

        self._is_shutting_down = False
        # None until run() loads it. The Security settings panel reads it
        # defensively (getattr(..., None)) for exactly that window.
        self.security_document: SecurityDocument | None = None
        self._shells: dict[str, AppShell] = {}
        # Maps NiceGUI client.id → haywire session_id so on_client_deleted can
        # resolve which session to tear down without monkey-patching the
        # Client object.
        self._client_to_session: dict[str, str] = {}

        # Bridges: each process-wide observable store → its cross-session signal.
        # Wired in on_startup (first moment a running loop exists), torn down in
        # on_app_shutdown. Holds the listener refs so remove_listener can undo them.
        self._error_ledger_listener: Callable[[], None] | None = None
        self._activity_tracker_listener: Callable[[], None] | None = None
        # The store the volumes listener was added to: set_volume_store() may swap the ambient one.
        self._volume_store: VolumeStore | None = None
        self._volume_store_listener: Callable[[], None] | None = None
        # The registry subscription holds a weak reference: this field keeps the callback alive.
        self._examples_location_listener: Callable[[str, SettingValue], None] | None = None

        # Installed in on_startup (needs the running loop), uninstalled on shutdown.
        self._error_hooks = ErrorHooks(self._session_of_client)

        self._register_lifecycle()

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def _register_lifecycle(self) -> None:
        """Register the app's NiceGUI lifecycle handlers: page deletion, shutdown and startup."""
        # on_delete, not on_disconnect: NiceGUI runs disconnect handlers on every websocket
        # drop, also one the page reconnects from.
        app.on_delete(self.on_client_deleted)
        app.on_shutdown(self.on_app_shutdown)
        app.on_startup(self._wire_store_broadcasts)
        app.on_startup(self._install_error_hooks)

    def _install_error_hooks(self) -> None:
        self._error_hooks.install()

    def _session_of_client(self, client_id: str) -> Session | None:
        session_id = self._client_to_session.get(client_id)
        return self.session_manager.get_session(session_id) if session_id else None

    def _wire_store_broadcasts(self) -> None:
        """Bridge each process-wide observable store to its cross-session signal.

        Runs once from ``app.on_startup`` — the first lifecycle callback inside
        the running event loop, so ``get_running_loop()`` is valid here (DI /
        setup_shared_services ran before ``ui.run()`` and had no loop). A store's
        zero-arg listener may fire on any thread (the ledger's from watchdog and
        registry scans); we hop back onto the loop with ``call_soon_threadsafe``
        before touching the single-threaded SignalBus via
        ``SignalDispatcher.broadcast``.

        The activity tracker is only ever mutated from the MCP request task on
        this loop, so it alone could broadcast directly. It is bridged the same
        way regardless: the ledger genuinely cannot (a watchdog thread has no
        running loop to fetch), and a pattern whose safe form is also its only
        form cannot be copied into a race.

        The volume store is written from the event loop (the Volumes editor) and
        from whatever thread enables a library (``ensure_volume``), so it is
        bridged the same way to ``VolumesChanged``.
        """
        loop = asyncio.get_running_loop()

        def _on_error_logged() -> None:
            loop.call_soon_threadsafe(lambda: self.signal_dispatcher.broadcast(ErrorLogged()))

        def _on_activity() -> None:
            loop.call_soon_threadsafe(lambda: self.signal_dispatcher.broadcast(FarmhandActivity()))

        self._error_ledger_listener = _on_error_logged
        get_error_ledger().add_listener(_on_error_logged)
        self._activity_tracker_listener = _on_activity
        get_activity_tracker().add_listener(_on_activity)

        def _on_volumes_changed() -> None:
            loop.call_soon_threadsafe(lambda: self.signal_dispatcher.broadcast(VolumesChanged()))

        self._volume_store = get_volume_store()
        self._volume_store_listener = _on_volumes_changed
        self._volume_store.add_listener(_on_volumes_changed)

        # The Examples volume moves with its setting, which the volume store does not hold.
        def _on_examples_location(_key: str, _value: SettingValue) -> None:
            _on_volumes_changed()

        self._examples_location_listener = _on_examples_location
        get_settings_registry().subscribe(EXAMPLES_LOCATION_KEY, _on_examples_location)

    def on_app_shutdown(self):
        """Clean up all resources on application shutdown."""
        if self._is_shutting_down:
            return
        self._is_shutting_down = True
        logger.info("Application shutdown initiated")

        # 1. Clean up all sessions
        logger.debug(f"Cleaning up {self.session_manager.session_count} sessions")
        self.session_manager.cleanup_all()

        # 2. Clean up stdout tee history (sinks are detached by each editor's own cleanup())
        try:
            get_stdout_tee().clear_history()
        except Exception as e:
            logger.warning(f"Error clearing stdout tee history: {e}")

        self._error_hooks.uninstall()

        # 3. Unwire the observable-store bridges (mirrors console bridge).
        if self._error_ledger_listener is not None:
            try:
                get_error_ledger().remove_listener(self._error_ledger_listener)
            except Exception as e:
                logger.warning(f"Error removing error-ledger listener: {e}")
            self._error_ledger_listener = None

        if self._activity_tracker_listener is not None:
            try:
                get_activity_tracker().remove_listener(self._activity_tracker_listener)
            except Exception as e:
                logger.warning(f"Error removing activity-tracker listener: {e}")
            self._activity_tracker_listener = None

        if self._volume_store is not None and self._volume_store_listener is not None:
            self._volume_store.remove_listener(self._volume_store_listener)
            self._volume_store = self._volume_store_listener = None

        if self._examples_location_listener is not None:
            get_settings_registry().unsubscribe(EXAMPLES_LOCATION_KEY, self._examples_location_listener)
            self._examples_location_listener = None

        logger.info("Application shutdown complete")

    def on_client_deleted(self, client):
        """Tear down the shell and session of a discarded page.

        A page is discarded when its tab is closed or reloaded and does not
        reconnect within ``reconnect_timeout``. Tears down the AppShell first,
        then detaches the session.
        SessionManager.remove_session does only state cleanup — UI cleanup
        is the shell's responsibility.
        """
        if self._is_shutting_down:
            return
        session_id = self._client_to_session.pop(client.id, None)
        if not session_id:
            return
        logger.debug(f"Client deleted, cleaning up session {session_id[:8]}")

        shell = self._shells.pop(session_id, None)
        if shell is not None:
            try:
                shell.cleanup()
            except Exception as e:
                logger.warning(f"Error cleaning up shell for session {session_id[:8]}: {e}")

        self.session_manager.remove_session(session_id)
        self.signal_dispatcher.broadcast(PresenceChanged())

    # ------------------------------------------------------------------
    # Shared services setup
    # ------------------------------------------------------------------

    def setup_library_system(self):
        """Initialize the library system service (shared across sessions)."""
        library_paths = []
        workspace_libs = os.path.join(self.workspace_root, "barn")
        if os.path.isdir(workspace_libs):
            library_paths.append(workspace_libs)

        # HostStore — engine bootstrap persistence the LibraryRegistry uses
        # to remember which libraries the user has disabled. File-backed
        # because this is a real workspace; an embedded / headless host
        # could pass HostStore.in_memory() or omit the argument entirely.
        host_store = HostStore(Path(self.workspace_root) / ".haywire" / "host.toml")

        # create_library_system_service.initialize() publishes both the
        # service (via set_library_system) and the injector (via
        # set_global_injector) BEFORE the enable phase, so AppState.on_enable
        # hooks can resolve framework services from the ambient context.
        self.library_service = create_library_system_service(
            workspace_root=self.workspace_root,
            library_paths=library_paths if library_paths else None,
            enable_file_watching=True,
            watch_settings=False,
            host_store=host_store,
        )
        logger.debug("Library system initialized")

    def setup_shared_services(self):
        """Setup services shared across all sessions."""
        from haywire.core.session.session_manager import SessionManager
        from haywire.core.signals import SignalDispatcher
        from haywire.core.state import LibraryStateContainer

        # Registries and factories (from DI)
        self.node_registry = self.library_service.get_node_registry()
        self.node_factory = self.library_service.get_node_factory()
        self.skin_factory = self.library_service.get_skin_factory()
        self.widget_factory = self.library_service.get_widget_factory()
        self.adapter_factory = self.library_service.get_adapter_factory()
        self.panel_registry = self.library_service.get_panel_registry()
        self.library_state_container = self.library_service.injector.get(LibraryStateContainer)

        # Both come from the DI container; each provider also publishes its
        # instance into the ambient context. The dispatcher is the fan-out
        # channel; the manager owns browser-session lifecycle only.
        self.signal_dispatcher = self.library_service.injector.get(SignalDispatcher)
        self.session_manager = self.library_service.injector.get(SessionManager)

        from haywire.core.session.workspace.manager import WorkspaceManager

        self.workspace_manager = WorkspaceManager(project_path=Path(self.workspace_root))

        # LibraryManager is published by haybale-marketplace as
        # LibraryManagerState. Persisted disabled-state is applied by the
        # library system during create_library_system_service.

        self._wire_stdout_scrollback()
        self._wire_stall_watchdog()

        logger.debug("Shared services configured")

    def _wire_stdout_scrollback(self) -> None:
        """Drive the stdout backlog cap from DebugSettings.

        The tee is a module-level instance created at import (before any
        SettingsRegistry exists), so it cannot read the setting itself — the
        value is pushed in here, once the library system has published the
        registry, and again on every change.

        Both the settings object and the callback are held on self: the
        subscription's bookkeeping (what ``unsubscribe`` would undo) lives on
        the ``DebugSettings`` instance, so dropping it would leak the cell
        adapter with no way left to detach it.
        """
        from haywire.core.debug.debug_settings import LOG_SCROLLBACK_LINES_KEY, DebugSettings

        self._debug_settings = DebugSettings()
        get_stdout_tee().max_history = getattr(self._debug_settings, LOG_SCROLLBACK_LINES_KEY)

        def _on_change(value, _old) -> None:
            get_stdout_tee().max_history = value

        self._scrollback_listener = _on_change
        self._debug_settings._subscribe_field(LOG_SCROLLBACK_LINES_KEY, _on_change)

    def _wire_stall_watchdog(self) -> None:
        """Run a ``StallWatchdog`` while ``DebugSettings.stall_watchdog_ms`` is above 0."""
        from haywire.core.debug.debug_settings import STALL_WATCHDOG_KEY
        from haywire.core.debug.stall_watchdog import StallWatchdog

        self._stall_watchdog: StallWatchdog | None = None

        def _apply(value, _old=None) -> None:
            if self._stall_watchdog is not None:
                self._stall_watchdog.stop()
                self._stall_watchdog = None
            if value:
                self._stall_watchdog = StallWatchdog(int(value))
                self._stall_watchdog.start()

        _apply(getattr(self._debug_settings, STALL_WATCHDOG_KEY))
        self._stall_listener = _apply
        self._debug_settings._subscribe_field(STALL_WATCHDOG_KEY, _apply)

    def setup_farmhand(self, port: int, document: SecurityDocument, *, tls: bool = False) -> None:
        """Mount the Farmhand MCP server if enabled (read once; restart to apply)."""
        from haywire_studio.farmhand.host import FarmhandHost
        from haywire_studio.farmhand.identity import write_identity

        if not document.farmhand.enabled:
            logging.getLogger(__name__).info("Farmhand: disabled (farmhand.enabled = false)")
            return
        self.farmhand_host = FarmhandHost(self.library_service, self.workspace_root, self.signal_dispatcher)
        self.farmhand_host.mount(port, document, tls=tls)

        try:
            write_identity(Path(self.workspace_root), port, auth_required=document.auth.enabled)
        except Exception:
            logging.getLogger(__name__).warning(
                "Farmhand: failed to write studio identity sidecar", exc_info=True
            )

    def save_workspace(self, shell=None, active_graph_path=None) -> None:
        """Save workspace snapshot atomically.

        Args:
            shell: The active AppShell. When provided, collects the current slot
                snapshot from it. When None, re-saves the existing snapshot.
            active_graph_path: Path of the currently active graph (unused here;
                retained for call-site compatibility — callers that need to persist
                haystack state call persistence.dump_haystack before this).
        """
        snapshot = self.workspace_manager.snapshot.copy()
        if shell is not None:
            slot_data = shell.collect_snapshot()
            snapshot.update(slot_data)
        self.workspace_manager.save(snapshot)

    # ------------------------------------------------------------------
    # UI creation
    # ------------------------------------------------------------------

    def setup_services(self):
        """Stub kept for compatibility."""
        pass

    def create_ui(self):
        """Register NiceGUI page routes."""

        @ui.page("/", title="Haywire")
        def main_page(request: Request):
            from nicegui import context

            from haywire.ui.app.shell import AppShell
            from haywire.ui.editor.registry import EditorRegistry

            logger.debug(f"Creating UI for session: {context.client.id[:8]}")

            editor_registry = self.library_service.injector.get(EditorRegistry)

            haywire_session = self.session_manager.create_session(
                app_state=self,
                workspace_manager=self.workspace_manager,
            )

            # The gate already verified the credential and stashed the principal
            # on the ASGI scope; `request.scope` IS that same dict. None means
            # authentication is off, which resolves to ADMIN.
            haywire_session.context.principal = request.scope.get(PRINCIPAL_SCOPE_KEY)
            haywire_session.context.from_loopback = is_loopback_request(request.scope)
            haywire_session.publish(PresenceChanged())

            # Map this client to its session so on_client_deleted can resolve
            # which session to tear down.
            self._client_to_session[context.client.id] = haywire_session.session_id

            # Set studio theme defaults on context before rendering
            haywire_session.context.active_workbench_theme_key = "haybale-studio:theme:HaywireDarkTheme"
            haywire_session.context.active_node_theme_key = "haybale-studio:theme:DefaultNodeTheme"

            app_shell = AppShell(haywire_session, editor_registry=editor_registry)
            self._shells[haywire_session.session_id] = app_shell
            app_shell.render()

    # ------------------------------------------------------------------
    # Run / cleanup
    # ------------------------------------------------------------------

    def cleanup(self):
        """Manual cleanup fallback."""
        self.on_app_shutdown()

    def _install_auth(self, document: SecurityDocument) -> bool:
        """Install the gate, the login routes and the access provider, if enabled.

        Returns whether authentication is on. Everything here is skipped when
        the document says disabled, so an auth-off install runs exactly the code
        it ran before this feature existed.

        The *document* argument is the sanitized one ``run()`` already read and
        validated; the cache below re-reads the same file live, which is what
        makes "remove a principal" an actual revocation rather than a request.
        """
        from nicegui import app as nicegui_app

        from haywire_studio.auth.cookies import load_or_create_secret
        from haywire_studio.auth.gate import AuthGateMiddleware
        from haywire_studio.auth.live import RosterCache, install_access_provider
        from haywire_studio.auth.login import register_login_routes

        if not document.auth.enabled:
            return False

        cache: RosterCache = RosterCache()
        secret: bytes = load_or_create_secret()
        install_access_provider(cache, workspace_root=self.workspace_root)
        register_login_routes(cache=cache, secret=secret)
        nicegui_app.add_middleware(
            AuthGateMiddleware,
            cache=cache,
            secret=secret,
            workspace_root=self.workspace_root,
        )
        self._auth_cache = cache
        logger.info(f"Authentication enabled — {len(document.auth.principals)} principal(s)")
        return True

    def _studio_port(self) -> int:
        """Return the configured studio port, or the default if no library declares the setting."""
        from haywire_studio.network import DEFAULT_STUDIO_PORT, STUDIO_PORT_KEY

        try:
            port, _ = self.library_service.get_settings_registry().resolve(STUDIO_PORT_KEY)
        except KeyError:
            logger.warning(
                f"HaywireApp: '{STUDIO_PORT_KEY}' setting is not registered — no library declares it. "
                f"Listening on the default port {DEFAULT_STUDIO_PORT}."
            )
            return DEFAULT_STUDIO_PORT
        return int(port)

    def run(self, *, open_browser: bool = True):
        """Run the application."""
        logger.info("Starting Haywire")
        self.create_ui()

        port = self._studio_port()
        document: SecurityDocument = self._load_security_document()
        self.security_document = document

        network = document.network
        host = "0.0.0.0" if network.exposed else "127.0.0.1"
        ssl_kwargs = _ssl_kwargs(network.tls_certfile, network.tls_keyfile)

        # Install the gate BEFORE the Farmhand mount so the root wrapper covers
        # /mcp too — one boundary, not a boundary with a documented hole beside it.
        self._install_auth(document)

        self.setup_farmhand(port, document, tls=bool(ssl_kwargs))

        if network.exposed:
            self._install_ip_allowlist(network)

        try:
            ui.run(
                host=host,
                port=port,
                show=open_browser,
                title="Haywire",
                reload=False,
                # How long a page keeps its session once NiceGUI has noticed its websocket
                # dropped; noticing takes up to one ping interval plus its timeout. A
                # 512-node graph load holds the browser's main thread for at most ~2 s.
                reconnect_timeout=15.0,
                **ssl_kwargs,  # type: ignore[arg-type]
            )
        except KeyboardInterrupt:
            logger.info("Keyboard interrupt received")
        finally:
            if not self._is_shutting_down:
                self.cleanup()

    @staticmethod
    def _load_security_document():
        """Read the security document, repairing a hand-edited one loudly.

        An unreadable document is fatal — it could equally be a disabled one,
        and guessing the benign reading is how a studio comes up unprotected.
        A *contradictory* document is not: it is repaired in the safe direction
        and every reason is logged at CRITICAL. Refusing to start there would be
        a lockout whose fix needs the UI it just took away.
        """
        from haywire_studio.security.document import load_document, sanitize
        from haywire_studio.security.errors import SecurityError

        try:
            raw = load_document()
        except SecurityError as exc:
            # A print, not a log: the reason the command refused to start (CS-L2).
            print(  # noqa: T201
                f"ERROR: Haywire cannot start — the security document is unreadable.\n  {exc}"
            )
            raise SystemExit(1) from exc

        document, reasons = sanitize(raw)
        for reason in reasons:
            logger.critical("Security: %s", reason)
        if reasons:
            logger.critical(
                "Security: the document above was applied in its safe form. "
                "Run 'haywire security status' to see what is actually in force."
            )
        return document

    @staticmethod
    def _install_ip_allowlist(network) -> None:
        """Install IPAllowlistMiddleware on the root ASGI app.

        Only called when the document says exposed — see run().

        Uses ``nicegui.app.add_middleware`` (nicegui.app is a FastAPI instance):
        Starlette's middleware stack wraps the whole ASGI callable, including
        mounted sub-apps such as NiceGUI's Socket.IO mount at /_nicegui_ws/, so
        the wrapper sees `websocket` scopes for UI traffic too, not just the
        initial HTTP page load. Verified behaviorally against a FastAPI app with
        a mounted WebSocketRoute sub-app (mirrors NiceGUI's own mount pattern):
        a middleware installed via add_middleware saw scope["type"] == "websocket"
        for traffic through the mount, and a middleware-issued reject
        (websocket.close) took effect before the sub-app was ever reached.

        Invalid CIDR entries in allowed_remote_ranges/trusted_proxies raise
        ValueError from the constructor; that must never be swallowed into a
        silently-unprotected startup, so it is surfaced here as a clear error
        and a clean process exit rather than either a raw traceback or a
        fail-open skip.

        Note: Starlette's ``add_middleware`` only records ``(cls, args, kwargs)``
        — it does NOT instantiate the class immediately, so a bad-CIDR
        ValueError from the constructor would otherwise surface much later
        (on first request, via ``build_middleware_stack()``) or not at all if
        the server never received one before shutdown. We construct once here
        purely to validate eagerly at startup, then let ``add_middleware``
        install the (now known-good) class for Starlette to instantiate again
        when it builds the real middleware stack.
        """
        from haywire_studio.network.ip_filter import IPAllowlistMiddleware

        allowed_ranges = list(network.allowed_ranges)
        trusted_proxies = list(network.trusted_proxies)

        if not trusted_proxies:
            logger.warning(
                "Network: expose_to_network is on but trusted_proxies is empty — "
                "X-Forwarded-For headers will be ignored. If this studio sits behind "
                "a reverse proxy, add the proxy's own peer IP to allowed_remote_ranges "
                "or configure trusted_proxies, or every client will appear to be the proxy."
            )

        try:
            # Validate eagerly (see docstring) — the throwaway instance's inner
            # `app` (None) is never invoked; it exists only to run the same CIDR
            # parsing the real, Starlette-owned instance will run later.
            IPAllowlistMiddleware(None, allowed_ranges=allowed_ranges, trusted_proxies=trusted_proxies)
        except ValueError as e:
            print(  # noqa: T201
                "ERROR: Haywire cannot start — invalid network settings.\n"
                f"  {e}\n"
                "Run 'haywire security status' to see the current configuration."
            )
            raise SystemExit(1) from e

        app.add_middleware(
            IPAllowlistMiddleware,
            allowed_ranges=allowed_ranges,
            trusted_proxies=trusted_proxies,
        )


# ---------------------------------------------------------------------------
# Entry points
# ---------------------------------------------------------------------------


def _ssl_kwargs(certfile: str, keyfile: str) -> dict[str, str]:
    """Build the uvicorn TLS kwargs, or exit with a clear message.

    NiceGUI's ``ui.run(**kwargs)`` forwards these to uvicorn and recognises the
    pair explicitly — it uses them to build the ``https://`` URL for the
    ``show=True`` auto-open browser. So HTTPS needs no patching, only a
    passthrough.

    Exactly one of the pair is always a misconfiguration: silently serving plain
    HTTP when the operator believes TLS is on would leak every session cookie on
    the wire. Fail loudly at startup instead, matching ``_install_ip_allowlist``.
    """
    if not certfile and not keyfile:
        return {}

    if bool(certfile) != bool(keyfile):
        print(  # noqa: T201
            "ERROR: Haywire cannot start — incomplete TLS configuration.\n"
            "  Set BOTH the certificate and key, or neither.\n"
            "  Run 'haywire ssl status' to see the current state."
        )
        raise SystemExit(1)

    for label, value in (("ssl_certfile", certfile), ("ssl_keyfile", keyfile)):
        if not Path(value).is_file():
            print(  # noqa: T201
                f"ERROR: Haywire cannot start — {label} does not point at a file: {value}\n"
                "  Run 'haywire ssl status' to see the current state."
            )
            raise SystemExit(1)

    return {"ssl_certfile": certfile, "ssl_keyfile": keyfile}


def run_app(*, open_browser: bool = True) -> int:
    """Launch the Haywire application. Returns the process exit code.

    Nothing reads the code today — it is the seam a future supervisor uses
    to distinguish "user quit" from "restart me".
    """
    # logging.getLogger("haywire.ui.editor.graph_canvas_manager").setLevel(logging.DEBUG)
    # use DebugSettings.log_ui instead

    # Install before HaywireApp() is constructed so the workspace banner and
    # library-system banner (printed during __init__) reach the Log panel too.
    # uvicorn also resolves ext://sys.stdout when it applies its logging config,
    # so this must happen before that config is built.
    get_stdout_tee().install()

    app_instance = HaywireApp()
    app.on_shutdown(app_instance.cleanup)
    app_instance.run(open_browser=open_browser)

    from haywire.core.update.confirmed import exit_code

    return exit_code()


def main():
    """Route ``haywire <subcommand>``, or launch the app when given none.

    Every subcommand registers its own parser and handler in
    :mod:`haywire_studio.cli`, which builds the parser
    (:func:`haywire_studio.cli.build_parser`); this only dispatches, so adding
    one never touches this file.
    """
    from haywire_studio.cli import build_parser  # heavy: every subcommand's module, needed only here

    args = build_parser().parse_args()

    handler = getattr(args, "handler", None)
    if handler is None:
        raise SystemExit(run_app(open_browser=not args.no_browser))
    raise SystemExit(handler(args))


if __name__ in {"__main__", "__mp_main__"}:
    main()

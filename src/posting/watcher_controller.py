"""File watch controller - maps watcher events to concrete application actions.

This module sits between the pure scheduling layer (:mod:`posting.watcher`)
and the Textual application. It takes :class:`~posting.watcher.FileWatchBatch`
instances produced by the watcher registry and translates them into concrete
side effects (reloading env, invalidating script caches, refreshing the
collection tree, reloading themes).

The controller is **stateless with respect to the UI** - all interactions
with the Textual app happen through explicit callbacks. This means the
controller can be unit-tested without running a Textual app, and the App
class stays lean.

Typical usage::

    controller = FileWatchController(
        environment_files=app.environment_files,
        session_env=app.session_env,
        use_host_environment=app.settings.use_host_environment,
        on_notify=app.notify,
        on_env_reloaded=lambda: app.env_changed_signal.publish(None),
        on_collection_changed=lambda: app.main_screen.collection_browser.reload_from_disk(),
        on_theme_changed=lambda theme: (
            app.register_theme(theme),
            app.set_reactive(type(app).theme, theme.name),
            app._watch_theme(theme.name),
        ),
        current_theme_name=lambda: app.theme,
    )

    async for batch in registry.events():
        controller.handle_batch(batch)
"""

from __future__ import annotations

from pathlib import Path
from typing import (
    Any,
    Callable,
    Iterable,
)

from posting.watcher import (
    FileChangeKind,
    FileWatchBatch,
    FileWatchEvent,
)

# Re-export for convenience
__all__ = [
    "FileWatchController",
    "FileChangeKind",
    "FileWatchBatch",
    "FileWatchEvent",
]


class FileWatchController:
    """Maps watcher event batches to application actions via callbacks.

    Parameters
    ----------
    environment_files:
        Paths to loaded dotenv files, in order.
    session_env:
        Mutable mapping of session-scoped environment variables.
    use_host_environment:
        Whether to merge host environment variables.
    on_notify:
        Callback for showing user-visible notifications.
        Signature: ``(title: str, message: str, timeout: int) -> None``
    on_env_reloaded:
        Called after environment files are successfully reloaded.
    on_collection_changed:
        Called when request files are added/modified/deleted. Should trigger
        a rebuild of the collection browser.
    on_theme_changed:
        Called when the active theme file changes. Receives the reloaded
        ``Theme`` object.
    current_theme_name:
        Callable that returns the name of the currently active theme.
    """

    def __init__(
        self,
        *,
        environment_files: Iterable[Path],
        session_env: dict[str, object],
        use_host_environment: bool,
        on_notify: Callable[..., None],
        on_env_reloaded: Callable[[], None],
        on_collection_changed: Callable[[], None],
        on_theme_changed: Callable[[Any], None],
        current_theme_name: Callable[[], str],
    ) -> None:
        self._environment_files = tuple(environment_files)
        self._session_env = session_env
        self._use_host_environment = use_host_environment
        self._on_notify = on_notify
        self._on_env_reloaded = on_env_reloaded
        self._on_collection_changed = on_collection_changed
        self._on_theme_changed = on_theme_changed
        self._current_theme_name = current_theme_name

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def handle_batch(self, batch: FileWatchBatch) -> None:
        """Process a single batch of file events.

        Each event kind in the batch maps to one reload action. Multiple
        events of the same kind within a batch trigger only a single
        reload (e.g. ten script changes cause one cache invalidation pass).
        """

        if batch.has(FileChangeKind.ENV_CHANGED):
            self._reload_env(
                batch.filter(FileChangeKind.ENV_CHANGED)
            )

        if batch.has(FileChangeKind.SCRIPT_CHANGED):
            self._reload_scripts(
                batch.filter(FileChangeKind.SCRIPT_CHANGED)
            )

        request_kinds = (
            FileChangeKind.REQUEST_ADDED,
            FileChangeKind.REQUEST_MODIFIED,
            FileChangeKind.REQUEST_DELETED,
        )
        if any(batch.has(kind) for kind in request_kinds):
            self._reload_collection()

        if batch.has(FileChangeKind.THEME_CHANGED):
            self._reload_theme(
                batch.filter(FileChangeKind.THEME_CHANGED)
            )

    # ------------------------------------------------------------------
    # Public mutators (called when app state changes at runtime)
    # ------------------------------------------------------------------

    def update_environment_files(self, paths: Iterable[Path]) -> None:
        """Update the set of watched environment files."""
        self._environment_files = tuple(paths)

    # ------------------------------------------------------------------
    # Internal reload actions
    # ------------------------------------------------------------------

    def _reload_env(self, events: list[FileWatchEvent]) -> None:
        """Reload environment files and publish change signal."""

        from posting.variables import load_variables, update_variables

        paths = [e.path for e in events]
        try:
            load_variables(
                self._environment_files,
                self._use_host_environment,
                avoid_cache=True,
            )
            update_variables(self._session_env)
            self._on_env_reloaded()
            self._on_notify(
                title="Environment changed",
                message=f"Reloaded {len(paths)} dotenv file(s)",
                timeout=3,
            )
        except Exception as e:
            import logging

            logging.getLogger(__name__).warning(
                f"Failed to reload environment: {e}"
            )

    def _reload_scripts(self, events: list[FileWatchEvent]) -> None:
        """Invalidate script module caches so changes are picked up."""

        from posting.scripts import uncache_module

        changed: list[Path] = []
        for event in events:
            try:
                uncache_module(str(event.path))
                changed.append(event.path)
            except Exception as e:
                import logging

                logging.getLogger(__name__).warning(
                    f"Failed to uncache {event.path}: {e}"
                )

        if changed:
            self._on_notify(
                "\n".join(f"• {p.name}" for p in changed),
                title=f"Script{'s' if len(changed) > 1 else ''} reloaded",
                timeout=2,
            )

    def _reload_collection(self) -> None:
        """Trigger a rebuild of the collection browser tree."""
        try:
            self._on_collection_changed()
        except Exception as e:
            import logging

            logging.getLogger(__name__).warning(
                f"Failed to reload collection tree: {e}"
            )

    def _reload_theme(self, events: list[FileWatchEvent]) -> None:
        """Reload the active theme if its file changed."""

        from posting.themes import load_user_theme

        current_name = self._current_theme_name()

        for event in events:
            try:
                theme = load_user_theme(event.path)
            except Exception as e:
                import logging

                logging.getLogger(__name__).warning(
                    f"Couldn't load theme from {event.path}: {e}"
                )
                continue

            if theme and theme.name == current_name:
                try:
                    self._on_theme_changed(theme)
                except Exception as e:
                    import logging

                    logging.getLogger(__name__).warning(
                        f"Error refreshing CSS: {e}"
                    )

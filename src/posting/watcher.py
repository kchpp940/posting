"""Unified file-system watcher for Posting.

This module provides a single scheduling layer for *all* file-system watching
in Posting - collection request files, environment files, Python scripts
and theme files. Instead of having multiple independent ``awatch`` subscriptions
(each creating its own OS-level watcher and potentially watching overlapping
directories), we consolidate everything through the :class:`WatcherRegistry`.

Architecture
------------

The registry owns a single :class:`PathWatcher` instance that multiplexes
all watched paths through one ``awatch`` call. Each logical group of paths
is a **named registration** (e.g. ``"collection"``, ``"environment"``,
``"theme"``) with its own classifier and enabled flag.

This module is **pure scheduling** - it only produces
:class:`FileWatchBatch` instances. It does **not** perform any UI actions,
side effects, or know about the App layer. The application layer is
responsible for mapping batches to concrete actions (reload env, uncache
scripts, refresh collection, reload themes).

Lifecycle
---------

1. App creates a :class:`WatcherRegistry` and registers named groups.
2. App starts a ``@work`` coroutine that iterates ``registry.events()``.
3. App maps each batch to actions and executes them.
4. When settings change, the app calls ``registry.enable(name)`` /
   ``registry.disable(name)`` / ``registry.update_paths(name, paths)``.
5. When the registry's active paths change, the running watcher is stopped
   cleanly (old ``awatch`` generator cancelled) and a new one is started
   with the updated path set. No OS watchers are left dangling.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import (
    AsyncIterator,
    Callable,
    Iterable,
    Protocol,
)


# ---------------------------------------------------------------------------
# Event types
# ---------------------------------------------------------------------------


class FileChangeKind(str, Enum):
    """All possible classifications for a file-system change."""

    REQUEST_ADDED = "request_added"
    REQUEST_MODIFIED = "request_modified"
    REQUEST_DELETED = "request_deleted"
    SCRIPT_CHANGED = "script_changed"
    ENV_CHANGED = "env_changed"
    THEME_CHANGED = "theme_changed"


@dataclass(frozen=True)
class FileWatchEvent:
    """A single classified change observed on a single path."""

    kind: FileChangeKind
    path: Path


@dataclass
class FileWatchBatch:
    """A debounced, deduplicated group of :class:`FileWatchEvent` instances."""

    events: tuple[FileWatchEvent, ...] = field(default_factory=tuple)

    def has(self, kind: FileChangeKind) -> bool:
        return any(event.kind == kind for event in self.events)

    def filter(self, kind: FileChangeKind) -> list[FileWatchEvent]:
        return [event for event in self.events if event.kind == kind]


# ---------------------------------------------------------------------------
# Classifier protocol
# ---------------------------------------------------------------------------


class Classifier(Protocol):
    """Callable that maps a raw ``watchfiles`` change to a :class:`FileWatchEvent` or ``None``."""

    def __call__(self, change_type: int, path: Path) -> FileWatchEvent | None: ...


# ---------------------------------------------------------------------------
# Built-in classifiers
# ---------------------------------------------------------------------------


def _classify_collection(
    request_suffix: str,
    change_type: int,
    path: Path,
) -> FileWatchEvent | None:
    """Classify files inside a Posting collection directory."""

    from watchfiles import Change

    name = path.name
    if name.endswith(".py"):
        return FileWatchEvent(FileChangeKind.SCRIPT_CHANGED, path)

    if name.endswith(request_suffix):
        ct = Change(change_type)
        if ct == Change.added:
            kind = FileChangeKind.REQUEST_ADDED
        elif ct == Change.deleted:
            kind = FileChangeKind.REQUEST_DELETED
        else:
            kind = FileChangeKind.REQUEST_MODIFIED
        return FileWatchEvent(kind, path)

    return None


def _classify_env(_change_type: int, path: Path) -> FileWatchEvent | None:
    """Classify environment (dotenv) files - any change is ENV_CHANGED."""
    return FileWatchEvent(FileChangeKind.ENV_CHANGED, path)


def _classify_theme(_change_type: int, path: Path) -> FileWatchEvent | None:
    """Classify theme files (``*.yml``/``*.yaml`` in a theme directory)."""
    if path.name.endswith((".yml", ".yaml")):
        return FileWatchEvent(FileChangeKind.THEME_CHANGED, path)
    return None


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------


@dataclass
class _NamedRegistration:
    """Internal record for a named group of watched paths."""

    name: str
    paths: tuple[Path, ...]
    classifier: Classifier
    enabled: bool


class WatcherRegistry:
    """Registry that owns a single multiplexed ``PathWatcher``.

    Each set of related paths is registered as a named group with its own
    classifier and enabled flag. The registry guarantees that:

    * At most one OS-level watcher exists per watched path
    * Named registrations can be toggled independently
    * Paths can be updated at runtime, with proper cleanup of the old watcher
    * No duplicate events when the same path is reachable via multiple entries
    """

    def __init__(self) -> None:
        self._registrations: dict[str, _NamedRegistration] = {}
        self._watcher: PathWatcher | None = None
        self._stop_event: asyncio.Event | None = None
        self._debounce = 0.25
        self._request_suffix = ".posting.yaml"

    # ------------------------------------------------------------------
    # Registration API
    # ------------------------------------------------------------------

    def register(
        self,
        name: str,
        paths: Iterable[Path],
        classifier: Classifier,
        enabled: bool = True,
    ) -> None:
        """Register a named group of paths for watching.

        If *name* already exists, it is replaced.
        """

        resolved = tuple(Path(p).resolve() for p in paths)
        self._registrations[name] = _NamedRegistration(
            name=name,
            paths=resolved,
            classifier=classifier,
            enabled=enabled,
        )
        self._request_restart()

    def unregister(self, name: str) -> None:
        """Remove a named registration."""

        if name in self._registrations:
            del self._registrations[name]
            self._request_restart()

    def enable(self, name: str) -> None:
        """Enable a named registration if it exists."""

        reg = self._registrations.get(name)
        if reg is not None and not reg.enabled:
            reg.enabled = True
            self._request_restart()

    def disable(self, name: str) -> None:
        """Disable a named registration if it exists."""

        reg = self._registrations.get(name)
        if reg is not None and reg.enabled:
            reg.enabled = False
            self._request_restart()

    def update_paths(self, name: str, paths: Iterable[Path]) -> None:
        """Replace the paths for an existing named registration."""

        reg = self._registrations.get(name)
        if reg is None:
            return
        resolved = tuple(Path(p).resolve() for p in paths)
        if resolved == reg.paths:
            return
        reg.paths = resolved
        self._request_restart()

    def is_enabled(self, name: str) -> bool:
        """Return ``True`` if the named registration exists and is enabled."""

        reg = self._registrations.get(name)
        return reg is not None and reg.enabled

    def has(self, name: str) -> bool:
        """Return ``True`` if a registration with *name* exists."""
        return name in self._registrations

    def stop(self) -> None:
        """Stop the underlying watcher and clear all registrations."""

        if self._stop_event is not None:
            self._stop_event.set()
        self._registrations.clear()
        self._watcher = None

    # ------------------------------------------------------------------
    # Event stream
    # ------------------------------------------------------------------

    async def events(
        self,
        debounce: float = 0.25,
        request_suffix: str = ".posting.yaml",
    ) -> AsyncIterator[FileWatchBatch]:
        """Yield batches of classified, deduplicated events.

        This generator is intended to be consumed in a single Textual ``@work``
        coroutine. If a second consumer tries to iterate, the second call
        returns immediately (empty generator) to avoid spawning duplicate
        OS watchers.
        """

        self._debounce = debounce
        self._request_suffix = request_suffix

        if self._watcher is not None and self._watcher._running:
            return

        while True:
            # Build the current set of active paths from enabled registrations.
            active_regs = [
                reg for reg in self._registrations.values() if reg.enabled
            ]
            if not active_regs:
                # No registrations are currently enabled; wait for a restart
                # signal before trying again.
                if self._stop_event is None:
                    self._stop_event = asyncio.Event()
                try:
                    await self._stop_event.wait()
                except asyncio.CancelledError:
                    return
                # After restart signal, clear it and re-check registrations.
                self._stop_event.clear()
                continue

            # Create and run a watcher for the current path set.
            self._stop_event = asyncio.Event()
            self._watcher = PathWatcher(
                registrations=active_regs,
                stop_event=self._stop_event,
                debounce=self._debounce,
                request_suffix=self._request_suffix,
            )

            try:
                async for batch in self._watcher._run():
                    yield batch
            except asyncio.CancelledError:
                return
            finally:
                # The watcher exited (either via stop or error). If it was
                # stopped due to a restart request, we'll loop back and
                # create a new watcher with updated paths. If it was a
                # permanent stop, ``_stop_event`` will remain set and
                # we'll exit the outer loop.
                self._watcher = None

            # If stop was requested permanently, exit.
            if self._stop_event is not None and self._stop_event.is_set():
                # Check if this was a restart request (registrations changed)
                # or a true stop. We distinguish by checking if any
                # registrations remain.
                if not self._registrations:
                    return

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _request_restart(self) -> None:
        """Request the running watcher to restart with updated registrations.

        If a watcher is running, it will exit on the next iteration and a
        new one will be created with the current path set. This ensures
        that old OS watchers are properly released before new ones are
        created.
        """

        if self._stop_event is not None and not self._stop_event.is_set():
            self._stop_event.set()

    # ------------------------------------------------------------------
    # Built-in convenience helpers
    # ------------------------------------------------------------------

    @staticmethod
    def collection_classifier(
        request_suffix: str = ".posting.yaml",
    ) -> Classifier:
        from functools import partial

        return partial(_classify_collection, request_suffix)

    @staticmethod
    def env_classifier() -> Classifier:
        return _classify_env

    @staticmethod
    def theme_classifier() -> Classifier:
        return _classify_theme


# ---------------------------------------------------------------------------
# PathWatcher - the internal async watcher implementation
# ---------------------------------------------------------------------------


class PathWatcher:
    """Internal implementation detail of the actual ``awatch`` loop.

    Not intended to be instantiated directly; use :class:`WatcherRegistry`.
    """

    def __init__(
        self,
        registrations: list[_NamedRegistration],
        stop_event: asyncio.Event,
        debounce: float,
        request_suffix: str,
    ) -> None:
        self._registrations = registrations
        self._stop_event = stop_event
        self._debounce = debounce
        self._request_suffix = request_suffix
        self._running = False

    async def _run(self) -> AsyncIterator[FileWatchBatch]:
        if self._running:
            return
        self._running = True
        try:
            from watchfiles import Change, awatch

            all_paths: list[Path] = []
            seen: set[Path] = set()
            for reg in self._registrations:
                for p in reg.paths:
                    resolved = Path(p).resolve() if Path(p).exists() else Path(p)
                    if resolved in seen:
                        continue
                    seen.add(resolved)
                    all_paths.append(p)

            if not all_paths:
                return

            pending: list[FileWatchEvent] = []
            debounce_task: asyncio.Task[None] | None = None

            async def flush() -> None:
                await asyncio.sleep(self._debounce)

            watcher_gen = awatch(*all_paths, stop_event=self._stop_event)
            try:
                async for raw_batch in watcher_gen:
                    for change_type, file_path in raw_batch:
                        event = self._classify(
                            Change(change_type), Path(file_path)
                        )
                        if event is not None:
                            pending.append(event)

                    if debounce_task is not None and not debounce_task.done():
                        debounce_task.cancel()
                    debounce_task = asyncio.create_task(flush())
                    try:
                        await debounce_task
                    except asyncio.CancelledError:
                        continue

                    if not pending:
                        continue

                    batch = FileWatchBatch(
                        events=_dedupe_events(pending)
                    )
                    pending.clear()
                    yield batch
            finally:
                if debounce_task is not None and not debounce_task.done():
                    debounce_task.cancel()
        finally:
            self._running = False

    def _classify(
        self, change_type: "Change", path: Path
    ) -> FileWatchEvent | None:
        """Run each registration's classifier against the changed path.

        Registrations are tested in reverse registration order so that
        more specific classifiers (e.g. env files) take precedence over
        general ones (e.g. collection directory) when a path matches
        multiple registrations.
        """

        resolved = path.resolve() if path.exists() else path

        for reg in reversed(self._registrations):
            if not reg.enabled:
                continue
            if resolved not in reg.paths:
                event = reg.classifier(int(change_type), path)
                if event is not None:
                    return event

        return None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _dedupe_events(
    events: list[FileWatchEvent],
) -> tuple[FileWatchEvent, ...]:
    """Collapse add+delete pairs for the same path into a single modify."""

    by_path: dict[Path, list[FileWatchEvent]] = {}
    for event in events:
        by_path.setdefault(event.path, []).append(event)

    result: list[FileWatchEvent] = []
    for path, grouped in by_path.items():
        kinds = {event.kind for event in grouped}
        has_add = FileChangeKind.REQUEST_ADDED in kinds
        has_del = FileChangeKind.REQUEST_DELETED in kinds
        has_mod = FileChangeKind.REQUEST_MODIFIED in kinds
        if (has_add and has_del) or (has_add and has_mod) or (has_del and has_mod):
            result.append(
                FileWatchEvent(FileChangeKind.REQUEST_MODIFIED, path)
            )
            continue
        seen_kinds: set[FileChangeKind] = set()
        for event in grouped:
            if event.kind in seen_kinds:
                continue
            seen_kinds.add(event.kind)
            result.append(event)

    return tuple(result)

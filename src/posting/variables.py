from __future__ import annotations

import re
import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Callable
from dotenv import dotenv_values


_VARIABLES_PATTERN = re.compile(
    r"(?:(?:^|[^\$])(?:\$\$)*)(\$(?:\{([a-zA-Z_]\w*)\}|([a-zA-Z_]\w*)|$))"
)


class SubstitutionError(Exception):
    """Raised when the user refers to a variable that doesn't exist."""


@dataclass
class VariableSource:
    """A single source of variables with a priority.
    
    Higher priority values override lower priority ones.
    """
    name: str
    priority: int
    variables: dict[str, object] = field(default_factory=dict)


class VariableStore:
    """Centralized store for managing variables from multiple sources.
    
    Responsibilities:
    - Track variable sources (env files, host environment, session variables)
    - Merge variables according to priority
    - Notify subscribers when variables change
    - Manage cache invalidation for dependent functions
    """
    
    def __init__(self) -> None:
        self._sources: list[VariableSource] = []
        self._merged_variables: dict[str, object] = {}
        self._subscribers: list[Callable[[], None]] = []
        self._env_files: tuple[Path, ...] = ()
        self._use_host_environment: bool = False
    
    def subscribe(self, callback: Callable[[], None]) -> None:
        """Subscribe to variable change notifications."""
        self._subscribers.append(callback)
    
    def unsubscribe(self, callback: Callable[[], None]) -> None:
        """Unsubscribe from variable change notifications."""
        if callback in self._subscribers:
            self._subscribers.remove(callback)
    
    def _notify_subscribers(self) -> None:
        """Notify all subscribers that variables have changed."""
        for callback in self._subscribers:
            callback()
    
    def _invalidate_caches(self) -> None:
        """Invalidate all function caches that depend on variables."""
        find_variables.cache_clear()
        variable_range_at_cursor.cache_clear()
        extract_variable_name.cache_clear()
    
    def _merge_sources(self) -> None:
        """Merge all variable sources according to priority."""
        sorted_sources = sorted(self._sources, key=lambda s: s.priority)
        merged: dict[str, object] = {}
        for source in sorted_sources:
            merged.update(source.variables)
        self._merged_variables = merged
    
    def _get_or_create_source(self, name: str, priority: int) -> VariableSource:
        """Get an existing source or create a new one."""
        for source in self._sources:
            if source.name == name:
                return source
        source = VariableSource(name=name, priority=priority)
        self._sources.append(source)
        return source
    
    def load_env_files(
        self,
        environment_files: tuple[Path, ...],
        use_host_environment: bool,
    ) -> dict[str, object]:
        """Load variables from environment files and optionally host environment.
        
        This is the authoritative source for file-based variables.
        Priority: env files (lowest) < host env (medium) < session (highest)
        """
        self._env_files = environment_files
        self._use_host_environment = use_host_environment
        
        file_variables: dict[str, object] = {
            key: value
            for file in environment_files
            for key, value in dotenv_values(file).items()
        }
        
        file_source = self._get_or_create_source("env_files", priority=10)
        file_source.variables = file_variables
        
        if use_host_environment:
            host_source = self._get_or_create_source("host_env", priority=20)
            host_source.variables = dict(os.environ)
        
        self._merge_sources()
        self._invalidate_caches()
        self._notify_subscribers()
        return self.get_all()
    
    def set_session_variables(self, variables: dict[str, object]) -> None:
        """Set session-level variables (highest priority)."""
        session_source = self._get_or_create_source("session", priority=100)
        session_source.variables = dict(variables)
        self._merge_sources()
        self._invalidate_caches()
        self._notify_subscribers()
    
    def update_session_variables(self, variables: dict[str, object]) -> None:
        """Update session-level variables."""
        session_source = self._get_or_create_source("session", priority=100)
        session_source.variables.update(variables)
        self._merge_sources()
        self._invalidate_caches()
        self._notify_subscribers()
    
    def clear_session_variables(self) -> None:
        """Clear all session variables."""
        session_source = self._get_or_create_source("session", priority=100)
        session_source.variables.clear()
        self._merge_sources()
        self._invalidate_caches()
        self._notify_subscribers()
    
    def get_all(self) -> dict[str, object]:
        """Get all merged variables."""
        return self._merged_variables.copy()
    
    def get(self, name: str, default: object = None) -> object | None:
        """Get a single variable by name."""
        return self._merged_variables.get(name, default)
    
    def reload(self) -> dict[str, object]:
        """Force a reload of all variable sources."""
        return self.load_env_files(self._env_files, self._use_host_environment)
    
    @property
    def env_files(self) -> tuple[Path, ...]:
        """Get the currently loaded environment files."""
        return self._env_files
    
    @property
    def use_host_environment(self) -> bool:
        """Whether host environment variables are enabled."""
        return self._use_host_environment


STORE = VariableStore()


def get_variables() -> dict[str, object]:
    """Get all current variables.
    
    This is a compatibility wrapper around the VariableStore.
    """
    return STORE.get_all()


def load_variables(
    environment_files: tuple[Path, ...],
    use_host_environment: bool,
    avoid_cache: bool = False,
) -> dict[str, object]:
    """Load variables from environment files.
    
    Compatibility wrapper around VariableStore.load_env_files().
    The avoid_cache parameter is deprecated - reload is now implicit.
    """
    return STORE.load_env_files(environment_files, use_host_environment)


def update_variables(new_variables: dict[str, object]) -> None:
    """Update session variables.
    
    Compatibility wrapper around VariableStore.update_session_variables().
    """
    STORE.update_session_variables(new_variables)


def set_session_variables(variables: dict[str, object]) -> None:
    """Set session variables (replacing existing ones)."""
    STORE.set_session_variables(variables)


def clear_session_variables() -> None:
    """Clear all session variables."""
    STORE.clear_session_variables()


def reload_variables() -> dict[str, object]:
    """Force a reload of all variable sources."""
    return STORE.reload()


def subscribe_to_variable_changes(callback: Callable[[], None]) -> None:
    """Subscribe to be notified when variables change."""
    STORE.subscribe(callback)


def unsubscribe_from_variable_changes(callback: Callable[[], None]) -> None:
    """Unsubscribe from variable change notifications."""
    STORE.unsubscribe(callback)


def find_variables(template_str: str) -> list[tuple[str, int, int]]:
    """Find all variable references in a template string.
    
    Results are cached; cache is cleared when variables change.
    """
    return [
        (m.group(2) or m.group(3), m.start(1), m.end(1))
        for m in re.finditer(_VARIABLES_PATTERN, template_str)
        if m.group(2) or m.group(3)
    ]


find_variables = lru_cache()(find_variables)


def variable_range_at_cursor(cursor: int, text: str) -> tuple[int, int] | None:
    """Find the range of the variable at the cursor position.
    
    Results are cached; cache is cleared when variables change.
    """
    if not text or cursor < 0 or cursor > len(text):
        return None

    for match in _VARIABLES_PATTERN.finditer(text):
        start, end = match.span(1)
        if start < cursor and (
            cursor < end or not match.group(2) and cursor == end == len(text)
        ):
            return start, end
    return None


variable_range_at_cursor = lru_cache()(variable_range_at_cursor)


def is_cursor_within_variable(cursor: int, text: str) -> bool:
    """Check if the cursor is positioned within a variable reference."""
    return variable_range_at_cursor(cursor, text) is not None


def find_variable_start(cursor: int, text: str) -> int:
    """Find the start position of the variable at the cursor."""
    variable_range = variable_range_at_cursor(cursor, text)
    return variable_range[0] if variable_range is not None else cursor


def find_variable_end(cursor: int, text: str) -> int:
    """Find the end position of the variable at the cursor."""
    if not text:
        return cursor

    variable_range = variable_range_at_cursor(cursor, text)
    return variable_range[1] if variable_range is not None else len(text)


def get_variable_at_cursor(cursor: int, text: str) -> str | None:
    """Get the variable text at the cursor position."""
    variable_range = variable_range_at_cursor(cursor, text)
    if variable_range is None:
        return None

    return text[variable_range[0] : variable_range[1]]


def extract_variable_name(variable_text: str) -> str:
    """Extract the variable name from a variable reference.
    
    Examples:
        >>> extract_variable_name("$var")
        'var'
        >>> extract_variable_name("${MY_VAR}")
        'MY_VAR'
    """
    if variable_text.startswith("${") and variable_text.endswith("}"):
        return variable_text[2:-1]
    elif variable_text.startswith("$"):
        return variable_text[1:]
    return variable_text


extract_variable_name = lru_cache()(extract_variable_name)


@dataclass
class VariableSnapshot:
    """Immutable snapshot of variables at a point in time.
    
    Components consume this snapshot rather than directly accessing the store,
    ensuring a consistent view of variables during a single render cycle.
    """
    variables: dict[str, object]
    
    def get(self, name: str, default: object = None) -> object | None:
        """Get a variable value from the snapshot."""
        return self.variables.get(name, default)
    
    def has(self, name: str) -> bool:
        """Check if a variable exists in the snapshot."""
        return name in self.variables
    
    def names(self) -> list[str]:
        """Get all variable names."""
        return list(self.variables.keys())
    
    def as_dict(self) -> dict[str, object]:
        """Get a copy of the variables as a dictionary."""
        return self.variables.copy()


class VariableViewController:
    """Controller for managing variable views across the UI.
    
    This adapter layer sits between the VariableStore (source of truth) and
    UI components. It provides:
    - A consistent snapshot of variables for components to consume
    - Centralized change notification
    - Convenience methods for common UI operations (candidates, highlighting)
    
    Components should never access STORE directly - they should only interact
    with this controller and consume the snapshots it provides.
    """
    
    def __init__(self, store: VariableStore = STORE) -> None:
        self._store = store
        self._snapshot = VariableSnapshot(variables=store.get_all())
        self._subscribers: list[Callable[[VariableSnapshot], None]] = []
        
        # Subscribe to store changes
        self._store.subscribe(self._on_store_changed)
    
    def _on_store_changed(self) -> None:
        """Called when the underlying store changes.
        
        Updates the snapshot and notifies all subscribers.
        """
        self._snapshot = VariableSnapshot(variables=self._store.get_all())
        self._notify_subscribers()
    
    def _notify_subscribers(self) -> None:
        """Notify all subscribers with the latest snapshot."""
        snapshot = self._snapshot
        for callback in self._subscribers:
            callback(snapshot)
    
    def subscribe(
        self, 
        callback: Callable[[VariableSnapshot], None]
    ) -> None:
        """Subscribe to variable changes.
        
        The callback will receive the latest VariableSnapshot.
        """
        self._subscribers.append(callback)
    
    def unsubscribe(
        self, 
        callback: Callable[[VariableSnapshot], None]
    ) -> None:
        """Unsubscribe from variable changes."""
        if callback in self._subscribers:
            self._subscribers.remove(callback)
    
    def snapshot(self) -> VariableSnapshot:
        """Get the current variable snapshot."""
        return self._snapshot
    
    def get_variable_candidates(self) -> list[str]:
        """Get variable names formatted for auto-completion (with $ prefix)."""
        return [f"${name}" for name in self._snapshot.names()]
    
    def has_variable(self, name: str) -> bool:
        """Check if a variable exists."""
        return self._snapshot.has(name)
    
    def get_variable(self, name: str, default: object = None) -> object | None:
        """Get a variable value."""
        return self._snapshot.get(name, default)
    
    def resolve_template(self, text: str) -> str:
        """Resolve variable references in a template string.
        
        Returns the string with variables replaced by their values.
        Raises SubstitutionError if a variable is not found.
        """
        variables = self._snapshot.as_dict()
        unresolved: set[str] = set()
        
        def replace_var(match: re.Match[str]) -> str:
            full = match.group(1)
            name = match.group(2) or match.group(3)
            if not name:
                return full
            if name in variables:
                return str(variables[name])
            unresolved.add(name)
            return full
        
        result = _VARIABLES_PATTERN.sub(replace_var, text)
        
        if unresolved:
            raise SubstitutionError(
                f"Undefined variables: {', '.join(sorted(unresolved))}"
            )
        
        return result


# Global controller instance for use throughout the app
VARIABLE_CONTROLLER = VariableViewController()

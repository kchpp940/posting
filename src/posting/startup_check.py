"""Unified startup configuration validation for Posting.

This module provides context-specific validation helpers that all share
the same core rules. Each scenario has its own required checks, but the
building blocks (_check_directory_exists, _check_file_readable,
validate_proxy_url) are reused across all of them.

Usage patterns:

    # TUI launch (needs writable collection, valid env files)
    result = validate_tui_startup(collection_path, env_files)

    # Import command output (needs writable parent directory)
    result = validate_import_output(output_path)

    # Direct collection load (needs existing collection, readable env)
    result = validate_collection_load(collection_path, env_files)

    # Export curl/yaml (just validate proxy URL on the request)
    validate_export_request(request_model)
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlparse


class StartupValidationError(Exception):
    """Raised when startup configuration validation fails."""


@dataclass
class StartupCheckResult:
    collection_path: Path
    env_paths: list[Path] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Core building blocks (shared by all context helpers)
# ---------------------------------------------------------------------------


def _check_directory_exists(path: Path, label: str) -> None:
    if not path.exists():
        raise StartupValidationError(f"{label} does not exist: {path}")
    if not path.is_dir():
        raise StartupValidationError(f"{label} is not a directory: {path}")


def _check_directory_writable(path: Path, label: str) -> None:
    _check_directory_exists(path, label)
    if not os.access(path, os.W_OK):
        raise StartupValidationError(f"{label} is not writable: {path}")


def _check_file_readable(path: Path, label: str) -> None:
    if not path.exists():
        raise StartupValidationError(f"{label} does not exist: {path}")
    if not path.is_file():
        raise StartupValidationError(f"{label} is not a file: {path}")
    if not os.access(path, os.R_OK):
        raise StartupValidationError(f"{label} is not readable: {path}")


def validate_proxy_url(proxy_url: str | None) -> str | None:
    """Validate the format of a proxy URL.

    Returns None if valid, or an error message string if invalid.
    """
    if not proxy_url or not proxy_url.strip():
        return None

    proxy_url = proxy_url.strip()

    try:
        parsed = urlparse(proxy_url)
    except Exception:
        return f"Proxy URL is malformed: {proxy_url!r}"

    if not parsed.scheme:
        return f"Proxy URL is missing a scheme (e.g. http://, https://, socks5://): {proxy_url!r}"

    valid_schemes = {"http", "https", "socks4", "socks4a", "socks5", "socks5h"}
    if parsed.scheme.lower() not in valid_schemes:
        return (
            f"Proxy URL has unsupported scheme {parsed.scheme!r}. "
            f"Valid schemes: {', '.join(sorted(valid_schemes))}"
        )

    if not parsed.netloc and not parsed.path:
        return f"Proxy URL has no host: {proxy_url!r}"

    return None


def _validate_env_file(env_path: Path, index: int, total: int) -> list[str]:
    """Validate an environment file. Returns a list of warnings."""
    warnings: list[str] = []

    label = f"Environment file ({index + 1}/{total})"
    _check_file_readable(env_path, label)

    try:
        content = env_path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        warnings.append(
            f"{label} at {env_path} could not be decoded as UTF-8; "
            "it may still load but some values may be garbled."
        )
        return warnings

    for line_no, line in enumerate(content.splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if "=" not in stripped and not stripped.startswith("export "):
            warnings.append(
                f"{label} at {env_path}:{line_no} has no '=' separator "
                f"and is not a comment: {stripped!r}"
            )

    return warnings


def _collect_and_validate_env(
    env: tuple[str, ...] | list[str],
) -> tuple[list[Path], list[str]]:
    """Resolve env paths, validate existence/readability, and collect warnings."""
    paths: list[Path] = []
    for e in env:
        p = Path(e).resolve()
        _check_file_readable(p, f"Environment file {e!r}")
        paths.append(p)

    warnings: list[str] = []
    total = len(paths)
    for idx, env_path in enumerate(paths):
        warnings.extend(_validate_env_file(env_path, idx, total))

    return paths, warnings


# ---------------------------------------------------------------------------
# Context-specific helpers
# ---------------------------------------------------------------------------


def validate_startup(
    collection: str | Path | None,
    env: tuple[str, ...] | list[str],
    *,
    check_writable: bool = False,
) -> StartupCheckResult:
    """Core validation function — validates collection and env files.

    This is the low-level building block. Prefer the context-specific helpers
    below for most call sites.

    Args:
        collection: Path to the collection directory. May be None for
            the default collection (directory will be created silently).
        env: Sequence of paths to .env files to load.
        check_writable: If True, also verify that the collection directory
            is writable.

    Returns:
        A StartupCheckResult with the resolved collection path and env
        paths. Warnings are accumulated in the result.

    Raises:
        StartupValidationError: If any critical check fails.
    """
    env_paths, warnings = _collect_and_validate_env(env)

    if collection is None:
        collection_path = _default_collection_path()
    else:
        collection_path = Path(collection).resolve()
        _check_directory_exists(collection_path, "Collection directory")

    if check_writable:
        _check_directory_writable(collection_path, "Collection directory")

    return StartupCheckResult(
        collection_path=collection_path,
        env_paths=env_paths,
        warnings=warnings,
    )


def validate_tui_startup(
    collection: str | Path | None,
    env: tuple[str, ...] | list[str],
) -> StartupCheckResult:
    """Validate configuration for launching the TUI.

    The TUI needs:
    - An existing (or auto-creatable) collection directory
    - Readable env files (with warnings for content issues)
    - A writable collection directory (to save requests)

    Args:
        collection: Path to the collection directory, or None for default.
        env: Sequence of paths to .env files to load.

    Returns:
        A StartupCheckResult with the resolved paths and any warnings.

    Raises:
        StartupValidationError: If any critical check fails.
    """
    return validate_startup(collection, env, check_writable=True)


def validate_collection_load(
    collection: str | Path,
    env: tuple[str, ...] | list[str] = (),
) -> StartupCheckResult:
    """Validate configuration for loading a collection directly (non-TUI).

    This is lighter than TUI startup — it only verifies that the collection
    exists and env files are readable, without requiring writability.

    Args:
        collection: Path to the collection directory (required, no default).
        env: Sequence of paths to .env files to load.

    Returns:
        A StartupCheckResult with the resolved paths and any warnings.

    Raises:
        StartupValidationError: If any critical check fails.
    """
    return validate_startup(collection, env, check_writable=False)


def validate_import_output(output_path: str | Path) -> Path:
    """Validate the output path for an import command.

    The parent directory must exist and be writable.

    Args:
        output_path: The target file or directory path for import output.

    Returns:
        The resolved parent directory Path.

    Raises:
        StartupValidationError: If the parent directory is missing or
        not writable.
    """
    path = Path(output_path).resolve()
    parent = path.parent
    _check_directory_writable(parent, "Import output directory")
    return parent


def validate_export_proxy(proxy_url: str | None) -> None:
    """Validate the proxy configuration before exporting a request.

    Raises StartupValidationError if the proxy URL is malformed.
    """
    error = validate_proxy_url(proxy_url)
    if error:
        raise StartupValidationError(error)


def validate_proxy_from_config(proxy_url: str | None) -> None:
    """Validate the proxy URL from a loaded config or request.

    Raises StartupValidationError if the proxy URL is malformed.
    """
    error = validate_proxy_url(proxy_url)
    if error:
        raise StartupValidationError(error)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _default_collection_path() -> Path:
    """Return the default collection directory, creating it if needed."""
    from posting.locations import default_collection_directory

    path = default_collection_directory()
    if not path.exists():
        try:
            path.mkdir(parents=True)
        except OSError:
            pass
    return path

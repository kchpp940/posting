from __future__ import annotations

import atexit
import os
import shutil
import tempfile
from pathlib import Path
from typing import Optional

from xdg_base_dirs import xdg_cache_home, xdg_config_home, xdg_data_home, xdg_state_home


class LocationService:
    _instance: Optional["LocationService"] = None
    _initialized: bool = False

    def __new__(cls) -> "LocationService":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self) -> None:
        if self._initialized:
            return
        self._app_name = "posting"
        self._temp_dir: Optional[Path] = None
        self._custom_config_file: Optional[Path] = None
        atexit.register(self._cleanup_temp_dir)
        self._initialized = True

    def _posting_directory(self, root: Path) -> Path:
        directory = root / self._app_name
        directory.mkdir(exist_ok=True, parents=True)
        return directory

    @property
    def config_dir(self) -> Path:
        return self._posting_directory(xdg_config_home())

    @property
    def data_dir(self) -> Path:
        return self._posting_directory(xdg_data_home())

    @property
    def cache_dir(self) -> Path:
        return self._posting_directory(xdg_cache_home())

    @property
    def state_dir(self) -> Path:
        return self._posting_directory(xdg_state_home())

    @property
    def log_dir(self) -> Path:
        log_dir = self.state_dir / "logs"
        log_dir.mkdir(exist_ok=True, parents=True)
        return log_dir

    @property
    def temp_dir(self) -> Path:
        if self._temp_dir is None:
            self._temp_dir = Path(tempfile.mkdtemp(prefix=f"{self._app_name}_"))
        return self._temp_dir

    @property
    def config_file(self) -> Path:
        if self._custom_config_file is not None:
            return self._custom_config_file
        return self.config_dir / "config.yaml"

    def set_config_file(self, path: Optional[Path]) -> None:
        self._custom_config_file = path.resolve() if path else None

    @property
    def theme_dir(self) -> Path:
        theme_dir = self.data_dir / "themes"
        theme_dir.mkdir(exist_ok=True, parents=True)
        return theme_dir

    @property
    def default_collection_dir(self) -> Path:
        return self.data_dir / "default"

    @property
    def script_cache_dir(self) -> Path:
        script_cache = self.cache_dir / "scripts"
        script_cache.mkdir(exist_ok=True, parents=True)
        return script_cache

    @property
    def response_cache_dir(self) -> Path:
        response_cache = self.cache_dir / "responses"
        response_cache.mkdir(exist_ok=True, parents=True)
        return response_cache

    def create_temp_file(
        self, suffix: str = "", prefix: str = "", delete: bool = True
    ) -> Path:
        if delete:
            fd, path = tempfile.mkstemp(
                suffix=suffix, prefix=prefix, dir=str(self.temp_dir)
            )
            os.close(fd)
            return Path(path)
        else:
            return Path(
                tempfile.mkstemp(suffix=suffix, prefix=prefix, dir=str(self.temp_dir))[1]
            )

    def create_temp_dir(self, suffix: str = "", prefix: str = "") -> Path:
        return Path(tempfile.mkdtemp(suffix=suffix, prefix=prefix, dir=str(self.temp_dir)))

    def _cleanup_temp_dir(self) -> None:
        if self._temp_dir is not None and self._temp_dir.exists():
            try:
                shutil.rmtree(self._temp_dir)
            except Exception:
                pass

    def cleanup_temp_files(self) -> None:
        self._cleanup_temp_dir()
        self._temp_dir = None

    def get_log_file(self, name: str = "posting.log") -> Path:
        return self.log_dir / name

    def rotate_logs(self, max_files: int = 5) -> None:
        log_dir = self.log_dir
        log_files = sorted(log_dir.glob("*.log*"), key=lambda p: p.stat().st_mtime)
        while len(log_files) > max_files:
            try:
                log_files[0].unlink()
                log_files.pop(0)
            except Exception:
                break


_locations = LocationService()


def config_directory() -> Path:
    return _locations.config_dir


def data_directory() -> Path:
    return _locations.data_dir


def cache_directory() -> Path:
    return _locations.cache_dir


def state_directory() -> Path:
    return _locations.state_dir


def log_directory() -> Path:
    return _locations.log_dir


def temp_directory() -> Path:
    return _locations.temp_dir


def config_file() -> Path:
    return _locations.config_file


def set_config_file(path: Optional[Path]) -> None:
    _locations.set_config_file(path)


def theme_directory() -> Path:
    return _locations.theme_dir


def default_collection_directory() -> Path:
    return _locations.default_collection_dir


def create_temp_file(suffix: str = "", prefix: str = "", delete: bool = True) -> Path:
    return _locations.create_temp_file(suffix, prefix, delete)


def create_temp_dir(suffix: str = "", prefix: str = "") -> Path:
    return _locations.create_temp_dir(suffix, prefix)


def cleanup_temp_files() -> None:
    _locations.cleanup_temp_files()


def get_log_file(name: str = "posting.log") -> Path:
    return _locations.get_log_file(name)


def get_location_service() -> LocationService:
    return _locations


class RuntimePathService:
    """High-level path service that encapsulates business path logic,
    preventing business code from directly knowing the directory structure."""

    _instance: Optional["RuntimePathService"] = None
    _initialized: bool = False

    def __new__(cls) -> "RuntimePathService":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self) -> None:
        if self._initialized:
            return
        self._locations = get_location_service()
        self._initialized = True

    def initialize_logging(self, log_level: str = "INFO") -> Path:
        """Initialize logging to write to the log directory.

        Args:
            log_level: The logging level to use.

        Returns:
            The path to the log file.
        """
        import logging

        log_file = self._locations.get_log_file()
        log_file.parent.mkdir(parents=True, exist_ok=True)

        self._locations.rotate_logs()

        logging.basicConfig(
            level=getattr(logging, log_level.upper(), logging.INFO),
            format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
            handlers=[
                logging.FileHandler(log_file),
                logging.StreamHandler(),
            ],
        )

        return log_file

    def get_script_cache_path(self, script_name: str) -> Path:
        """Get the cache path for a script.

        Args:
            script_name: The name of the script.

        Returns:
            The path to the script cache file.
        """
        cache_dir = self._locations.script_cache_dir
        safe_name = script_name.replace("/", "_").replace("\\", "_")
        return cache_dir / f"{safe_name}.cache"

    def save_script_cache(self, script_name: str, content: str) -> Path:
        """Save script content to cache.

        Args:
            script_name: The name of the script.
            content: The content to cache.

        Returns:
            The path to the cached script file.
        """
        cache_path = self.get_script_cache_path(script_name)
        cache_path.write_text(content, encoding="utf-8")
        return cache_path

    def load_script_cache(self, script_name: str) -> str | None:
        """Load script content from cache.

        Args:
            script_name: The name of the script.

        Returns:
            The cached content if available, None otherwise.
        """
        cache_path = self.get_script_cache_path(script_name)
        if cache_path.exists():
            return cache_path.read_text(encoding="utf-8")
        return None

    def clear_script_cache(self, script_name: str | None = None) -> None:
        """Clear script cache.

        Args:
            script_name: The name of the script to clear. If None, clear all.
        """
        if script_name:
            cache_path = self.get_script_cache_path(script_name)
            if cache_path.exists():
                cache_path.unlink()
        else:
            cache_dir = self._locations.script_cache_dir
            for file in cache_dir.glob("*.cache"):
                file.unlink()

    def get_response_cache_path(self, request_id: str) -> Path:
        """Get the cache path for a response.

        Args:
            request_id: The unique identifier for the request.

        Returns:
            The path to the response cache file.
        """
        cache_dir = self._locations.response_cache_dir
        return cache_dir / f"{request_id}.json"

    def save_response_cache(self, request_id: str, data: dict) -> Path:
        """Save response data to cache.

        Args:
            request_id: The unique identifier for the request.
            data: The response data to cache.

        Returns:
            The path to the cached response file.
        """
        import json

        cache_path = self.get_response_cache_path(request_id)
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        return cache_path

    def load_response_cache(self, request_id: str) -> dict | None:
        """Load response data from cache.

        Args:
            request_id: The unique identifier for the request.

        Returns:
            The cached response data if available, None otherwise.
        """
        import json

        cache_path = self.get_response_cache_path(request_id)
        if cache_path.exists():
            return json.loads(cache_path.read_text(encoding="utf-8"))
        return None

    def clear_response_cache(self, request_id: str | None = None) -> None:
        """Clear response cache.

        Args:
            request_id: The request ID to clear. If None, clear all.
        """
        if request_id:
            cache_path = self.get_response_cache_path(request_id)
            if cache_path.exists():
                cache_path.unlink()
        else:
            cache_dir = self._locations.response_cache_dir
            for file in cache_dir.glob("*.json"):
                file.unlink()

    def get_default_import_output_path(self, collection_name: str) -> Path:
        """Get the default output path for importing a collection.

        Args:
            collection_name: The name of the collection.

        Returns:
            The path to the default import output directory.
        """
        return self._locations.default_collection_dir / collection_name

    def get_default_export_path(self, collection_name: str) -> Path:
        """Get the default export path for a collection.

        Args:
            collection_name: The name of the collection.

        Returns:
            The path to the default export file.
        """
        return self._locations.default_collection_dir / f"{collection_name}.posting.yaml"

    def create_temp_file_for_editor(
        self, content: str, suffix: str = ""
    ) -> Path:
        """Create a temporary file for editing content.

        Args:
            content: The content to write to the temp file.
            suffix: The file suffix.

        Returns:
            The path to the temporary file.
        """
        temp_file = self._locations.create_temp_file(suffix=suffix)
        temp_file.write_text(content, encoding="utf-8")
        return temp_file

    def cleanup_temp_files(self) -> None:
        """Clean up all temporary files created by the application."""
        self._locations.cleanup_temp_files()

    @property
    def log_file(self) -> Path:
        """Get the current log file path."""
        return self._locations.get_log_file()

    @property
    def temp_dir(self) -> Path:
        """Get the temporary directory path."""
        return self._locations.temp_dir

    @property
    def config_file(self) -> Path:
        """Get the config file path."""
        return self._locations.config_file

    @property
    def config_dir(self) -> Path:
        """Get the config directory path."""
        return self._locations.config_dir

    @property
    def data_dir(self) -> Path:
        """Get the data directory path."""
        return self._locations.data_dir

    @property
    def theme_dir(self) -> Path:
        """Get the theme directory path."""
        return self._locations.theme_dir

    @property
    def cache_dir(self) -> Path:
        """Get the cache directory path."""
        return self._locations.cache_dir

    @property
    def default_collection_dir(self) -> Path:
        """Get the default collection directory path."""
        return self._locations.default_collection_dir

    def set_config_file(self, path: Optional[Path]) -> None:
        """Set a custom config file path.

        Args:
            path: The path to the config file, or None to reset to default.
        """
        self._locations.set_config_file(path)


_runtime_path_service = RuntimePathService()


def get_runtime_path_service() -> RuntimePathService:
    return _runtime_path_service

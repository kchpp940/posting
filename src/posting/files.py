from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from posting.save_request import FILE_SUFFIX, slugify


import os
import re


NamingStyle = Literal["slug", "preserve", "camelcase"]


class ImportError(Exception):
    """Base exception for import-related errors."""
    pass


class InvalidNameError(ImportError):
    """Raised when a name cannot be sanitized to a valid file/directory name."""
    pass


class DuplicateEndpointError(ImportError):
    """Raised when duplicate endpoints are detected during import."""
    pass


@dataclass
class SkippedRequest:
    """Information about a request that was skipped during import."""
    method: str
    name: str
    reason: str
    path: str | None = None


def _slugify_directory_name(name: str, max_length: int = 100) -> str:
    if not name or not name.strip():
        raise InvalidNameError("Directory name cannot be empty")
    sanitized = slugify(name)
    if not sanitized:
        raise InvalidNameError(f"Cannot sanitize directory name: {name!r}")
    if len(sanitized) > max_length:
        sanitized = sanitized[:max_length].rstrip("-")
    if not is_valid_filename(sanitized):
        raise InvalidNameError(f"Invalid directory name after sanitization: {sanitized!r}")
    return sanitized


def _preserve_directory_name(name: str, max_length: int = 255) -> str:
    if not name or not name.strip():
        raise InvalidNameError("Directory name cannot be empty")
    sanitized = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name.strip())
    sanitized = sanitized.rstrip(". ")
    if len(sanitized) > max_length:
        sanitized = sanitized[:max_length].rstrip(". ")
    if not sanitized:
        raise InvalidNameError(f"Cannot sanitize directory name: {name!r}")
    return sanitized


def _slugify_file_stem(name: str, method: str | None = None, max_length: int = 100) -> str:
    if not name or not name.strip():
        if method:
            name = method
        else:
            raise InvalidNameError("Request name cannot be empty")
    sanitized = slugify(name)
    if not sanitized:
        if method:
            sanitized = slugify(method)
        else:
            raise InvalidNameError(f"Cannot sanitize request name: {name!r}")
    if len(sanitized) > max_length:
        sanitized = sanitized[:max_length].rstrip("-")
    if not is_valid_filename(sanitized):
        raise InvalidNameError(f"Invalid file name after sanitization: {sanitized!r}")
    return sanitized


def _camelcase_file_stem(name: str, method: str | None = None, max_length: int = 200) -> str:
    if not name or not name.strip():
        if method:
            name = method
        else:
            raise InvalidNameError("Request name cannot be empty")
    file_stem = "".join(
        word.capitalize()
        for word in re.sub(r"[^A-Za-z0-9\.]+", " ", name).split()
    )
    if not file_stem:
        if method:
            file_stem = method.upper()
        else:
            raise InvalidNameError(f"Cannot sanitize request name: {name!r}")
    if len(file_stem) > max_length:
        file_stem = file_stem[:max_length]
    if not is_valid_filename(file_stem):
        raise InvalidNameError(f"Invalid file name after sanitization: {file_stem!r}")
    return file_stem


_DIRECTORY_SANITIZERS: dict[NamingStyle, Callable[[str], str]] = {
    "slug": _slugify_directory_name,
    "preserve": _preserve_directory_name,
    "camelcase": _preserve_directory_name,
}


_FILE_STEM_SANITIZERS: dict[NamingStyle, Callable[[str, str | None], str]] = {
    "slug": _slugify_file_stem,
    "preserve": _slugify_file_stem,
    "camelcase": _camelcase_file_stem,
}


class ImportPathAllocator:
    """Manages path allocation for imported requests and directories.

    Ensures unique file and directory names across an import batch,
    tracks skipped requests with their reasons, and supports different
    naming styles for directories and request files independently.

    Can be configured to check for existing files/directories on disk
    (for importing into existing collections or saving to disk) or to
    only check within the current batch (for new collections).
    """

    def __init__(
        self,
        root_directory: Path,
        directory_naming_style: NamingStyle = "slug",
        file_naming_style: NamingStyle = "slug",
        number_padding: int = 2,
        check_disk: bool = False,
    ) -> None:
        """Initialize the path allocator.

        Args:
            root_directory: The root directory for the import.
            directory_naming_style: The naming style to use for directories.
                - "slug": kebab-case (e.g., "user-endpoints")
                - "preserve": preserve original name, only remove invalid chars
                - "camelcase": CamelCase (e.g., "UserEndpoints")
            file_naming_style: The naming style to use for request files.
                - "slug": kebab-case (e.g., "get-users")
                - "preserve": preserve original name, slugify for files
                - "camelcase": CamelCase (e.g., "GetUsers")
            number_padding: Number of digits for suffix numbers (e.g., 2 → "-01").
            check_disk: Whether to check for existing files/directories on disk.
                - True: Check both in-memory batch and disk (for existing collections)
                - False: Only check in-memory batch (for new collections)
        """
        self.root_directory = root_directory
        self.directory_naming_style = directory_naming_style
        self.file_naming_style = file_naming_style
        self.number_padding = number_padding
        self.check_disk = check_disk
        self._directory_sanitizer = _DIRECTORY_SANITIZERS[directory_naming_style]
        self._file_stem_sanitizer = _FILE_STEM_SANITIZERS[file_naming_style]
        self._seen_paths: dict[Path, set[Path]] = {}
        self._seen_dirs: dict[Path, set[str]] = {}
        self.skipped_requests: list[SkippedRequest] = []

    def _get_or_create_dir_context(self, parent_path: Path) -> None:
        if parent_path not in self._seen_paths:
            self._seen_paths[parent_path] = set()
        if parent_path not in self._seen_dirs:
            self._seen_dirs[parent_path] = set()

    def allocate_directory(
        self,
        name: str,
        parent_path: Path,
        create: bool = True,
    ) -> Path:
        """Allocate a unique directory path.

        Args:
            name: The original directory name (will be sanitized).
            parent_path: The parent directory path.
            create: Whether to create the directory on disk.

        Returns:
            A unique Path for the directory.

        Raises:
            InvalidNameError: If the name cannot be sanitized.
        """
        self._get_or_create_dir_context(parent_path)

        sanitized = self._directory_sanitizer(name)
        candidate = sanitized
        counter = 1

        while candidate in self._seen_dirs[parent_path] or (
            self.check_disk and (parent_path / candidate).exists()
        ):
            candidate = f"{sanitized}-{counter:0{self.number_padding}d}"
            counter += 1

        self._seen_dirs[parent_path].add(candidate)
        dir_path = parent_path / candidate

        if create:
            dir_path.mkdir(parents=True, exist_ok=True)

        return dir_path

    def allocate_request_path(
        self,
        name: str,
        method: str,
        parent_path: Path,
    ) -> Path:
        """Allocate a unique request file path.

        Args:
            name: The original request name (will be sanitized).
            method: The HTTP method.
            parent_path: The parent directory path.

        Returns:
            A unique Path for the request file.

        Raises:
            InvalidNameError: If the name cannot be sanitized.
        """
        self._get_or_create_dir_context(parent_path)

        file_stem = self._file_stem_sanitizer(name, method)
        candidate_name = f"{file_stem}{FILE_SUFFIX}"
        candidate_path = parent_path / candidate_name

        counter = 1
        while candidate_path in self._seen_paths[parent_path] or (
            self.check_disk and candidate_path.exists()
        ):
            candidate_name = f"{file_stem}-{counter:0{self.number_padding}d}{FILE_SUFFIX}"
            candidate_path = parent_path / candidate_name
            counter += 1

        self._seen_paths[parent_path].add(candidate_path)
        return candidate_path

    def skip_request(
        self,
        method: str,
        name: str,
        reason: str,
        path: str | None = None,
    ) -> None:
        """Record a skipped request.

        Args:
            method: The HTTP method.
            name: The request name.
            reason: Why the request was skipped.
            path: The request URL path (optional).
        """
        self.skipped_requests.append(
            SkippedRequest(method=method, name=name, reason=reason, path=path)
        )

    @property
    def total_skipped(self) -> int:
        """Total number of skipped requests."""
        return len(self.skipped_requests)

    def get_skipped_summary(self) -> str:
        """Get a human-readable summary of skipped requests."""
        if not self.skipped_requests:
            return ""
        lines = [f"Skipped {self.total_skipped} requests due to naming issues:"]
        for skip in self.skipped_requests:
            location = skip.path or skip.name
            lines.append(f"  - {skip.method} {location}: {skip.reason}")
        return "\n".join(lines)


def sanitize_directory_name(name: str, max_length: int = 100) -> str:
    """Sanitize a string to be used as a directory name (slug style).

    Args:
        name: The original name to sanitize.
        max_length: Maximum length of the sanitized name.

    Returns:
        A sanitized directory name.

    Raises:
        InvalidNameError: If the name cannot be sanitized to a valid directory name.
    """
    return _slugify_directory_name(name, max_length)


def sanitize_request_name(name: str, method: str | None = None, max_length: int = 100) -> str:
    """Sanitize a request name to be used as a file stem (slug style).

    Args:
        name: The original request name.
        method: Optional HTTP method to prepend for uniqueness.
        max_length: Maximum length of the sanitized name.

    Returns:
        A sanitized request name suitable for use as a file stem.

    Raises:
        InvalidNameError: If the name cannot be sanitized to a valid file name.
    """
    return _slugify_file_stem(name, method, max_length)


def get_unique_directory_name(base_name: str, parent_directory: Path) -> str:
    """Generate a unique directory name by appending a number if it already exists.

    Args:
        base_name: The base directory name.
        parent_directory: The parent directory to check for existing directories.

    Returns:
        A unique directory name.
    """
    allocator = ImportPathAllocator(
        root_directory=parent_directory,
        directory_naming_style="slug",
        file_naming_style="slug",
        check_disk=True,
    )
    path = allocator.allocate_directory(base_name, parent_directory, create=False)
    return path.name


def get_unique_request_path(
    name: str,
    method: str,
    parent_directory: Path,
    seen_paths: set[Path] | None = None,
) -> Path:
    """Generate a unique request file path, checking both filesystem and in-memory set.

    Args:
        name: The request name (will be sanitized).
        method: The HTTP method.
        parent_directory: The directory where the file will be saved.
        seen_paths: Optional set of paths already reserved in this import session.

    Returns:
        A unique Path for the request file.
    """
    allocator = ImportPathAllocator(
        root_directory=parent_directory,
        directory_naming_style="slug",
        file_naming_style="slug",
        check_disk=True,
    )
    if seen_paths:
        allocator._seen_paths[parent_directory] = seen_paths
    return allocator.allocate_request_path(name, method, parent_directory)


def is_valid_filename(filename: str) -> bool:
    # Check if the filename is empty or None
    if not filename or filename.strip() == "":
        return False

    # Ensure the filename doesn't contain path separators
    if os.path.sep in filename or (os.path.altsep and os.path.altsep in filename):
        return False

    # Check if the filename is too long (255 characters is a common limit)
    if len(filename) > 255:
        return False

    # Check for reserved names (Windows)
    reserved_names = [
        "CON",
        "PRN",
        "AUX",
        "NUL",
        "COM1",
        "COM2",
        "COM3",
        "COM4",
        "COM5",
        "COM6",
        "COM7",
        "COM8",
        "COM9",
        "LPT1",
        "LPT2",
        "LPT3",
        "LPT4",
        "LPT5",
        "LPT6",
        "LPT7",
        "LPT8",
        "LPT9",
    ]
    name_without_ext = os.path.splitext(filename)[0].upper()
    if name_without_ext in reserved_names:
        return False

    if (
        re.search(r"\.\.", filename)
        or filename.startswith(".")
        or filename.endswith(".")
    ):
        return False

    return True


def get_request_file_stem_and_suffix(file_name: str) -> tuple[str, str]:
    if file_name.endswith(FILE_SUFFIX) or file_name.endswith("posting.yml"):
        file_name_parts = file_name.split(".")
        file_suffix = ".".join(file_name_parts[-2:])
        file_stem = ".".join(file_name_parts[:-2])
    else:
        raise ValueError(f"Not a request file: {file_name}")
    return file_stem, file_suffix


def request_file_exists(file_name: str, parent_directory: Path) -> bool:
    """Return True if a file with the same stem exists in the given parent directory, otherwise False.

    Args:
        file_name (str): The name of the file to check for.
        parent_directory (Path): The parent directory to check in.

    Returns:
        bool: True if a file with the same stem exists in the given parent directory, otherwise False.
    """
    for path in parent_directory.iterdir():
        if not path.name.endswith(FILE_SUFFIX) or path.name.endswith("posting.yml"):
            continue

        stem = path.stem
        i = stem.rfind(".")
        if 0 < i < len(stem) - 1:
            name = stem[:i]
            file_stem, _ = get_request_file_stem_and_suffix(file_name)
            if name == file_stem:
                return True
        else:
            continue

    return False


def get_unique_request_filename(file_name: str, parent_directory: Path) -> str:
    """
    Generate a unique filename by appending a number if the file already exists.

    Args:
        file_name (str): The original filename.
        parent_directory (Path): The directory where the file will be saved.

    Returns:
        str: A unique filename with a number appended if necessary.
    """
    if not request_file_exists(file_name, parent_directory):
        return file_name

    file_stem, _ = get_request_file_stem_and_suffix(file_name)

    # Check for existing numbered files to determine pad width and next number
    existing_files = set(parent_directory.glob(f"{file_stem}*posting.yaml")) | set(
        parent_directory.glob(f"{file_stem}*posting.yml")
    )
    existing_file_names = {f.name for f in existing_files}

    # Keep checking candidate file names until we find a unique one.
    candidate_name = file_name
    while candidate_name in existing_file_names:
        # get the highest number
        try:
            candidate_stem, _ = get_request_file_stem_and_suffix(candidate_name)
        except ValueError:
            # Not a request file.
            continue

        split_candidate_stem = candidate_stem.rsplit("-", 1)
        if len(split_candidate_stem) == 2:
            try:
                width = len(split_candidate_stem[1])
                number = int(split_candidate_stem[1])
            except ValueError:
                width = 2
                number = 0
        else:
            width = 2
            number = 0

        number = int(number) + 1
        candidate_name = f"{file_stem}-{number:0{width}d}.posting.yaml"

    return candidate_name

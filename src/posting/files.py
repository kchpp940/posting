from pathlib import Path

from posting.save_request import (
    FILE_SUFFIX,
    FILE_SUFFIXES,
    REQUEST_FILE_GLOBS,
    get_request_file_suffix,
    is_request_file,
)

import os
import re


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
    """Parse a request filename into its stem and suffix parts.

    Args:
        file_name: The filename to parse.

    Returns:
        A tuple of (stem, suffix) where suffix is either .posting.yaml or .posting.yml.

    Raises:
        ValueError: If the filename is not a request file.
    """
    if not is_request_file(file_name):
        raise ValueError(f"Not a request file: {file_name}")

    suffix = get_request_file_suffix(file_name)
    stem = file_name[: -len(suffix)]
    return stem, suffix


def request_file_exists(file_name: str, parent_directory: Path) -> bool:
    """Return True if a file with the same stem exists in the given parent directory, otherwise False.

    Args:
        file_name: The name of the file to check for.
        parent_directory: The parent directory to check in.

    Returns:
        bool: True if a file with the same stem exists in the given parent directory, otherwise False.
    """
    if not is_request_file(file_name):
        return False

    if not parent_directory.exists():
        return False

    file_stem, _ = get_request_file_stem_and_suffix(file_name)

    for path in parent_directory.iterdir():
        if not is_request_file(path.name):
            continue

        stem, _ = get_request_file_stem_and_suffix(path.name)
        if stem == file_stem:
            return True

    return False


def get_unique_request_filename(file_name: str, parent_directory: Path) -> str:
    """Generate a unique filename by appending a number if the file already exists.

    Preserves the original file suffix (.posting.yaml or .posting.yml) if it was
    explicitly provided by the user.

    Args:
        file_name: The original filename.
        parent_directory: The directory where the file will be saved.

    Returns:
        A unique filename with a number appended if necessary.
    """
    if not is_request_file(file_name):
        return file_name

    if not parent_directory.exists():
        return file_name

    if not request_file_exists(file_name, parent_directory):
        return file_name

    file_stem, original_suffix = get_request_file_stem_and_suffix(file_name)

    existing_files: set[Path] = set()
    for glob_pattern in REQUEST_FILE_GLOBS:
        existing_files.update(parent_directory.glob(f"{file_stem}*{glob_pattern}"))

    candidate_name = file_name
    while True:
        if not request_file_exists(candidate_name, parent_directory):
            break

        try:
            candidate_stem, _ = get_request_file_stem_and_suffix(candidate_name)
        except ValueError:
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
        candidate_name = f"{file_stem}-{number:0{width}d}{original_suffix}"

    return candidate_name
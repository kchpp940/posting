from __future__ import annotations

import os
import re
from pathlib import Path
from typing import NamedTuple

from posting.collection import RequestModel


FILE_SUFFIX = ".posting.yaml"
ALT_FILE_SUFFIX = ".posting.yml"

_INVALID_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_INVALID_PATH_CHARS = re.compile(r'[<>:"|?*\x00-\x1f]')

_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
    "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
}


class PathAllocation(NamedTuple):
    file_name: str
    directory: Path
    full_path: Path


def slugify(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")


def sanitize_filename(name: str) -> str:
    name = _INVALID_FILENAME_CHARS.sub("_", name)
    name = name.strip().strip(".")
    if len(name) > 255:
        name = name[:255]
    name_without_ext = os.path.splitext(name)[0].upper()
    if name_without_ext in _RESERVED_NAMES:
        name = f"_{name}"
    if not name:
        name = "untitled"
    return name


def generate_request_filename(request_title: str) -> str:
    return slugify(request_title)


def is_valid_filename(filename: str) -> bool:
    if not filename or filename.strip() == "":
        return False
    if os.path.sep in filename or (os.path.altsep and os.path.altsep in filename):
        return False
    if len(filename) > 255:
        return False
    name_without_ext = os.path.splitext(filename)[0].upper()
    if name_without_ext in _RESERVED_NAMES:
        return False
    if re.search(r"\.\.", filename) or filename.startswith(".") or filename.endswith("."):
        return False
    return True


def is_valid_directory(path: str) -> bool:
    if not path or ".." in path or path.startswith("/") or ":" in path:
        return False
    if _INVALID_PATH_CHARS.search(path):
        return False
    return True


def get_request_file_stem_and_suffix(file_name: str) -> tuple[str, str]:
    if file_name.endswith(FILE_SUFFIX):
        return file_name[: -len(FILE_SUFFIX)], FILE_SUFFIX
    if file_name.endswith(ALT_FILE_SUFFIX):
        return file_name[: -len(ALT_FILE_SUFFIX)], ALT_FILE_SUFFIX
    raise ValueError(f"Not a request file: {file_name}")


def request_file_exists(file_name: str, parent_directory: Path) -> bool:
    if not parent_directory.exists():
        return False
    try:
        file_stem, _ = get_request_file_stem_and_suffix(file_name)
    except ValueError:
        return False
    for path in parent_directory.iterdir():
        if not (path.name.endswith(FILE_SUFFIX) or path.name.endswith(ALT_FILE_SUFFIX)):
            continue
        try:
            stem, _ = get_request_file_stem_and_suffix(path.name)
        except ValueError:
            continue
        if stem == file_stem:
            return True
    return False


def get_unique_request_filename(file_name: str, parent_directory: Path) -> str:
    if not request_file_exists(file_name, parent_directory):
        return file_name

    file_stem, suffix = get_request_file_stem_and_suffix(file_name)

    existing_files = set()
    if parent_directory.exists():
        existing_files = {
            f.name for f in parent_directory.glob(f"{file_stem}*{FILE_SUFFIX}")
        } | {
            f.name for f in parent_directory.glob(f"{file_stem}*{ALT_FILE_SUFFIX}")
        }

    candidate_name = file_name
    while candidate_name in existing_files:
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
        number += 1
        candidate_name = f"{file_stem}-{number:0{width}d}{suffix}"

    return candidate_name


def allocate_request_path(
    request_name: str,
    parent_directory: Path,
    preferred_file_name: str | None = None,
    auto_resolve_conflict: bool = True,
) -> PathAllocation:
    if preferred_file_name:
        file_name = sanitize_filename(preferred_file_name)
    else:
        file_name = generate_request_filename(request_name)

    if not (file_name.endswith(FILE_SUFFIX) or file_name.endswith(ALT_FILE_SUFFIX)):
        file_name += FILE_SUFFIX

    if auto_resolve_conflict:
        file_name = get_unique_request_filename(file_name, parent_directory)

    full_path = parent_directory / file_name

    return PathAllocation(
        file_name=file_name,
        directory=parent_directory,
        full_path=full_path,
    )


def assign_path_to_request(
    request: RequestModel,
    parent_directory: Path,
    preferred_file_name: str | None = None,
    auto_resolve_conflict: bool = True,
) -> PathAllocation:
    allocation = allocate_request_path(
        request_name=request.name,
        parent_directory=parent_directory,
        preferred_file_name=preferred_file_name,
        auto_resolve_conflict=auto_resolve_conflict,
    )
    request.path = allocation.full_path
    return allocation


def save_request_with_allocation(
    request: RequestModel,
    parent_directory: Path,
    preferred_file_name: str | None = None,
    auto_resolve_conflict: bool = True,
) -> PathAllocation:
    allocation = assign_path_to_request(
        request=request,
        parent_directory=parent_directory,
        preferred_file_name=preferred_file_name,
        auto_resolve_conflict=auto_resolve_conflict,
    )
    request.save_to_disk(allocation.full_path)
    return allocation

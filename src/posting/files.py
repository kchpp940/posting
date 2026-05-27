from pathlib import Path

from posting.path_service import (
    FILE_SUFFIX,
    get_request_file_stem_and_suffix as _get_request_file_stem_and_suffix,
    get_unique_request_filename as _get_unique_request_filename,
    is_valid_filename as _is_valid_filename,
    request_file_exists as _request_file_exists,
)


def is_valid_filename(filename: str) -> bool:
    if filename is None:
        return False
    return _is_valid_filename(filename)


def get_request_file_stem_and_suffix(file_name: str) -> tuple[str, str]:
    return _get_request_file_stem_and_suffix(file_name)


def request_file_exists(file_name: str, parent_directory: Path) -> bool:
    return _request_file_exists(file_name, parent_directory)


def get_unique_request_filename(file_name: str, parent_directory: Path) -> str:
    return _get_unique_request_filename(file_name, parent_directory)

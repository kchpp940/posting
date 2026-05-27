from posting.path_service import (
    FILE_SUFFIX,
    generate_request_filename as _generate_request_filename,
    slugify as _slugify,
)


def slugify(text: str) -> str:
    return _slugify(text)


def generate_request_filename(request_title: str) -> str:
    return _generate_request_filename(request_title)

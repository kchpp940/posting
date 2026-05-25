from __future__ import annotations
import re


FILE_SUFFIX = ".posting.yaml"
FILE_SUFFIXES = (".posting.yaml", ".posting.yml")
REQUEST_FILE_GLOBS = ("*.posting.yaml", "*.posting.yml")


def is_request_file(filename: str) -> bool:
    """Check if a filename is a request file (ends with either .posting.yaml or .posting.yml)."""
    return filename.endswith(FILE_SUFFIXES)


def get_request_file_suffix(filename: str) -> str:
    """Get the suffix of a request file. Raises ValueError if not a request file."""
    for suffix in FILE_SUFFIXES:
        if filename.endswith(suffix):
            return suffix
    raise ValueError(f"Not a request file: {filename}")


def slugify(text: str) -> str:
    """Slugify a string."""
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")


def generate_request_filename(request_title: str) -> str:
    """Generate a filename for a request, NOT including the file suffix."""
    return slugify(request_title)

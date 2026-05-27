from __future__ import annotations

import bisect
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence
from urllib.parse import urlparse

from posting.collection import Collection, RequestModel
from posting.files import get_unique_request_filename
from posting.save_request import generate_request_filename


@dataclass
class CreateRequestResult:
    request: RequestModel
    parent_path: Path
    sibling_index: int


@dataclass
class DuplicateRequestResult:
    request: RequestModel
    sibling_index: int


class RequestService:
    """Pure business logic for request operations.

    This service has no dependencies on Textual or UI components.
    It operates purely on data models and file system paths.
    """

    @staticmethod
    def extract_base_url(url: str) -> str | None:
        """Extract the base URL from a full URL for caching purposes."""
        try:
            parsed_url = urlparse(url)
            if parsed_url.scheme and parsed_url.netloc:
                return f"{parsed_url.scheme}://{parsed_url.netloc}"
        except Exception:
            return None
        return None

    @staticmethod
    def cache_base_url(request: RequestModel, cache: set[str]) -> str | None:
        """Extract and cache the base URL from a request.

        Returns:
            The cached base URL if it was added, None otherwise.
        """
        base_url = RequestService.extract_base_url(request.url)
        if base_url:
            cache.add(base_url)
        return base_url

    @staticmethod
    def find_parent_collection(
        root_collection: Collection,
        relative_path: str,
    ) -> Collection:
        """Find or create the parent collection for a given relative path.

        Traverses the path, creating intermediate collections as needed.

        Args:
            root_collection: The root collection.
            relative_path: Relative path from root (e.g., "users/active").

        Returns:
            The parent collection at the end of the path.
        """
        path_parts = relative_path.strip(os.path.sep).split(os.path.sep)
        current = root_collection
        subpath = root_collection.path

        for part in path_parts:
            if part == ".":
                continue

            subpath = subpath / part

            found = False
            for child in current.children:
                if child.name == part:
                    current = child
                    found = True
                    break

            if not found:
                new_collection = Collection(name=part, path=subpath)
                current.children.append(new_collection)
                current.children.sort(key=lambda x: x.name)
                current = new_collection

        return current

    @staticmethod
    def insert_request_sorted(
        collection: Collection,
        request: RequestModel,
    ) -> int:
        """Insert a request into a collection in sorted order.

        Returns:
            The index at which the request was inserted.
        """
        index = bisect.bisect_right(collection.requests, request)
        if index < len(collection.requests):
            collection.requests.insert(index, request)
        else:
            collection.requests.append(request)
        return index

    @staticmethod
    def create_request(
        root_collection: Collection,
        root_path: Path,
        title: str,
        file_name: str,
        description: str,
        directory: str,
        template: RequestModel | None = None,
    ) -> CreateRequestResult:
        """Create a new request and save it to disk.

        Args:
            root_collection: The root collection.
            root_path: The root directory path.
            title: The request title.
            file_name: The file name (with .posting.yaml suffix).
            description: The request description.
            directory: The directory relative to root.
            template: Optional request to copy data from.

        Returns:
            CreateRequestResult containing the new request and its location.
        """
        if directory.strip() == "":
            directory = "."

        final_path = root_path / directory / file_name

        if template is not None:
            new_request = template.model_copy(
                update={
                    "name": title,
                    "description": description,
                    "path": final_path,
                }
            )
        else:
            new_request = RequestModel(
                name=title,
                path=final_path,
                description=description,
            )

        parent_collection = RequestService.find_parent_collection(
            root_collection, directory
        )
        sibling_index = RequestService.insert_request_sorted(
            parent_collection, new_request
        )

        new_request.save_to_disk(final_path)

        return CreateRequestResult(
            request=new_request,
            parent_path=parent_collection.path,
            sibling_index=sibling_index,
        )

    @staticmethod
    def quick_duplicate_request(
        request: RequestModel,
        sibling_requests: Sequence[RequestModel],
    ) -> DuplicateRequestResult:
        """Duplicate a request with an auto-generated unique filename.

        Args:
            request: The request to duplicate.
            sibling_requests: Other requests in the same directory.

        Returns:
            DuplicateRequestResult containing the new request.
        """
        original_path = request.path
        if not original_path:
            raise ValueError("Request must have a path to duplicate")

        new_name = request.name
        new_filename = generate_request_filename(new_name) + ".posting.yaml"
        new_filename = get_unique_request_filename(new_filename, original_path.parent)
        new_path = original_path.parent / new_filename

        new_request = request.model_copy(
            update={"name": new_name, "path": new_path}
        )
        new_request.save_to_disk(new_path)

        index = bisect.bisect_right(sibling_requests, new_request)
        return DuplicateRequestResult(request=new_request, sibling_index=index)

    @staticmethod
    def delete_request(request: RequestModel) -> None:
        """Delete a request from disk.

        Args:
            request: The request to delete.
        """
        request.delete_from_disk()

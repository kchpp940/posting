from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Literal
from urllib.parse import urlparse

from posting.collection import Collection, RequestModel, RequestOrganizeInfo
from posting.files import get_unique_request_filename
from posting.save_request import generate_request_filename


OrganizeStrategy = Literal["tag", "method", "host", "original"]


def set_organize_info(
    root_collection: Collection,
    request_path: Path | str,
    info: RequestOrganizeInfo,
) -> None:
    """Set organize metadata for a request in the root collection's index.

    This is the unified helper for both OpenAPI and Postman imports.
    """
    root_collection.set_organize_info(request_path, info)


@dataclass
class MoveResult:
    """Result of a move/rename operation."""

    success: bool
    old_path: Path
    new_path: Path
    message: str = ""


def move_request(
    root_collection: Collection,
    request: RequestModel,
    new_path: Path,
) -> MoveResult:
    """Unified function to move or rename a request.

    This handles:
    1. Moving the file on disk
    2. Updating request.path
    3. Updating metadata paths (organize_index, favorites, recent)
    4. Saving the request and metadata

    Args:
        root_collection: The root collection containing the metadata index.
        request: The request to move/rename.
        new_path: The new path for the request.

    Returns:
        MoveResult indicating success or failure.
    """
    old_path = request.path
    if not old_path:
        return MoveResult(
            success=False,
            old_path=Path(""),
            new_path=new_path,
            message="Request has no existing path",
        )

    if old_path == new_path:
        return MoveResult(
            success=True,
            old_path=old_path,
            new_path=new_path,
            message="Path unchanged",
        )

    if new_path.exists():
        return MoveResult(
            success=False,
            old_path=old_path,
            new_path=new_path,
            message="Destination path already exists",
        )

    try:
        new_path.parent.mkdir(parents=True, exist_ok=True)
        old_path.rename(new_path)
        request.path = new_path
        root_collection.update_request_path_in_metadata(old_path, new_path)
        request.save_to_disk(new_path)
        root_collection.save_metadata(root_collection.path)

        return MoveResult(
            success=True,
            old_path=old_path,
            new_path=new_path,
        )
    except Exception as e:
        return MoveResult(
            success=False,
            old_path=old_path,
            new_path=new_path,
            message=str(e),
        )


@dataclass
class MoveOperation:
    request: RequestModel
    old_path: Path
    new_path: Path
    conflict: bool = False


@dataclass
class OrganizePreview:
    strategy: OrganizeStrategy
    operations: list[MoveOperation] = field(default_factory=list)
    conflicts: list[MoveOperation] = field(default_factory=list)

    @property
    def has_conflicts(self) -> bool:
        return len(self.conflicts) > 0

    @property
    def total_moves(self) -> int:
        return len(self.operations)


_host_cache: dict[str, str] = {}


def _extract_host(request: RequestModel) -> str:
    cache_key = request.url
    if cache_key in _host_cache:
        return _host_cache[cache_key]

    try:
        parsed = urlparse(request.url)
        if parsed.netloc:
            host = parsed.netloc.replace(":", "_")
            _host_cache[cache_key] = host
            return host
    except Exception:
        pass

    _host_cache[cache_key] = "unknown-host"
    return "unknown-host"


def _extract_tag(request: RequestModel, collection: Collection) -> str:
    if not request.path:
        return "untagged"

    info = collection.get_organize_info(request.path)
    if info and info.tags:
        return info.tags[0]
    return "untagged"


def _extract_method(request: RequestModel) -> str:
    return request.method.upper()


def _extract_original_directory(request: RequestModel, collection: Collection) -> str:
    if not request.path:
        return ""

    info = collection.get_organize_info(request.path)
    if info and info.original_directory:
        return info.original_directory
    return ""


def collect_all_requests(collection: Collection) -> list[RequestModel]:
    requests: list[RequestModel] = []

    def _collect(coll: Collection) -> None:
        requests.extend(coll.requests)
        for child in coll.children:
            _collect(child)

    _collect(collection)
    return requests


def generate_organize_preview(
    collection: Collection,
    strategy: OrganizeStrategy,
) -> OrganizePreview:
    preview = OrganizePreview(strategy=strategy)
    collection_root = collection.path

    all_requests = collect_all_requests(collection)
    target_paths: set[Path] = set()

    for request in all_requests:
        if not request.path:
            continue

        old_path = request.path

        if strategy == "tag":
            group_name = _extract_tag(request, collection)
        elif strategy == "method":
            group_name = _extract_method(request)
        elif strategy == "host":
            group_name = _extract_host(request)
        elif strategy == "original":
            group_name = _extract_original_directory(request, collection)
        else:
            group_name = ""

        if group_name:
            target_dir = collection_root / group_name
        else:
            target_dir = collection_root

        file_stem = generate_request_filename(request.name)
        target_filename = f"{file_stem}.posting.yaml"
        new_path = target_dir / target_filename

        if new_path == old_path:
            continue

        if new_path in target_paths or new_path.exists():
            conflict_op = MoveOperation(
                request=request,
                old_path=old_path,
                new_path=new_path,
                conflict=True,
            )
            preview.conflicts.append(conflict_op)
            preview.operations.append(conflict_op)
        else:
            op = MoveOperation(
                request=request,
                old_path=old_path,
                new_path=new_path,
                conflict=False,
            )
            preview.operations.append(op)

        target_paths.add(new_path)

    return preview


def resolve_conflicts(preview: OrganizePreview) -> None:
    for op in preview.conflicts:
        if not op.conflict:
            continue
        unique_name = get_unique_request_filename(
            op.new_path.name, op.new_path.parent
        )
        op.new_path = op.new_path.parent / unique_name
        op.conflict = False


def execute_organize(
    preview: OrganizePreview,
    collection: Collection,
) -> list[tuple[RequestModel, Path]]:
    results: list[tuple[RequestModel, Path]] = []

    for op in preview.operations:
        if op.conflict:
            continue

        move_result = move_request(collection, op.request, op.new_path)
        if move_result.success:
            results.append((op.request, op.new_path))
        else:
            print(f"Error moving {op.old_path} to {op.new_path}: {move_result.message}")

    return results


def remove_empty_directories(collection_root: Path) -> None:
    for dirpath in sorted(
        collection_root.rglob("*"), key=lambda p: len(str(p)), reverse=True
    ):
        if (
            dirpath.is_dir()
            and dirpath != collection_root
            and not any(dirpath.iterdir())
        ):
            try:
                dirpath.rmdir()
            except OSError:
                pass

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from posting.path_service import PathAllocation, save_request_with_allocation

if TYPE_CHECKING:
    from posting.collection import RequestModel


def create_new_request(
    name: str,
    parent_directory: Path,
    description: str = "",
    preferred_file_name: str | None = None,
    auto_resolve_conflict: bool = True,
    template: RequestModel | None = None,
) -> tuple[RequestModel, PathAllocation]:
    from posting.collection import RequestModel

    if template is not None:
        request = template.model_copy(
            update={
                "name": name,
                "description": description,
                "path": None,
            }
        )
    else:
        request = RequestModel(
            name=name,
            description=description,
        )
    allocation = save_request_with_allocation(
        request=request,
        parent_directory=parent_directory,
        preferred_file_name=preferred_file_name,
        auto_resolve_conflict=auto_resolve_conflict,
    )
    return request, allocation


def duplicate_request(
    source_request: RequestModel,
    parent_directory: Path,
    new_name: str | None = None,
    auto_resolve_conflict: bool = True,
) -> tuple[RequestModel, PathAllocation]:
    target_name = new_name if new_name is not None else source_request.name
    request = source_request.model_copy(
        update={
            "name": target_name,
            "path": None,
        }
    )
    allocation = save_request_with_allocation(
        request=request,
        parent_directory=parent_directory,
        auto_resolve_conflict=auto_resolve_conflict,
    )
    return request, allocation

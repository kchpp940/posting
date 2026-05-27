from __future__ import annotations

import os
from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable

from textual.widgets.tree import TreeNode

from posting.collection import Collection, RequestModel
from posting.widgets.collection.actions import (
    RequestCreateRequested,
    RequestDeleteRequested,
    RequestDeleteWithConfirmationRequested,
    RequestDuplicateRequested,
    RequestQuickDuplicateRequested,
)
from posting.widgets.collection.messages import CollectionNode
from posting.widgets.collection.services import RequestService

if TYPE_CHECKING:
    from posting.widgets.collection.browser import CollectionTree


@dataclass
class TreePatch:
    """A description of changes to apply to the tree UI.

    The controller returns patches instead of directly mutating the tree,
    so that the browser remains the sole owner of UI state.
    """

    new_nodes: list[tuple[RequestModel, TreeNode[CollectionNode], int | None]]
    """(request, parent_node, sibling_index) to add."""
    remove_nodes: list[TreeNode[CollectionNode]]
    """Nodes to remove."""
    set_open: TreeNode[CollectionNode] | None
    """Node to set as currently_open."""
    select_node: TreeNode[CollectionNode] | None
    """Node to select (highlight cursor)."""


class CollectionActionController:
    """Orchestrates the request action flow.

    Responsibilities:
    - Handle action messages from the tree
    - Drive modal dialogs (create request, delete confirmation)
    - Call RequestService for business logic
    - Produce TreePatch objects describing UI updates

    The controller does NOT directly mutate the tree. It returns patches
    that the browser applies. This keeps the browser as the single place
    that owns tree state, while the controller owns the action logic.

    For synchronous operations (quick duplicate, direct delete), a TreePatch
    is returned directly. For asynchronous operations (modals), the controller
    accepts a callback that will receive the patch when ready.
    """

    def __init__(self, tree: CollectionTree) -> None:
        self._tree = tree

    @property
    def _root(self) -> TreeNode[CollectionNode]:
        return self._tree.root

    @property
    def _root_collection(self) -> Collection:
        return self._root.data

    @property
    def _root_path(self):
        return self._root.data.path

    @property
    def _app(self):
        return self._tree.app

    @property
    def _screen(self):
        return self._tree.screen

    async def handle_create(
        self, event: RequestCreateRequested, patch_callback: Callable[[TreePatch | None], None]
    ) -> None:
        """Handle a request to create a new request (with modal).

        Args:
            event: The create request message
            patch_callback: Callback to receive the TreePatch when ready
        """
        await self._run_create_flow(template=event.template, patch_callback=patch_callback)

    async def handle_duplicate(
        self, event: RequestDuplicateRequested, patch_callback: Callable[[TreePatch | None], None]
    ) -> None:
        """Handle a request to duplicate (opens modal).

        Args:
            event: The duplicate request message
            patch_callback: Callback to receive the TreePatch when ready
        """
        await self._run_create_flow(template=event.request, patch_callback=patch_callback)

    def handle_quick_duplicate(
        self, event: RequestQuickDuplicateRequested
    ) -> TreePatch | None:
        """Handle a quick duplicate (no modal).

        Returns:
            TreePatch with the new node to add, or None
        """
        return self._quick_duplicate_patch(event.request, event.node)

    def handle_delete(self, event: RequestDeleteRequested) -> TreePatch | None:
        """Handle a delete (no confirmation).

        Returns:
            TreePatch with the node to remove, or None
        """
        return self._delete_patch(event.request, event.node)

    async def handle_delete_with_confirmation(
        self,
        event: RequestDeleteWithConfirmationRequested,
        patch_callback: Callable[[TreePatch | None], None]
    ) -> None:
        """Handle a delete with confirmation dialog.

        Args:
            event: The delete request message
            patch_callback: Callback to receive the TreePatch when ready
        """
        await self._delete_with_confirmation_flow(
            event.request, event.node, patch_callback
        )

    async def _run_create_flow(
        self,
        template: RequestModel | None,
        patch_callback: Callable[[TreePatch | None], None],
    ) -> None:
        """Run the full create/duplicate flow with modal.

        When the modal completes, patch_callback will be called with
        either a TreePatch (success) or None (cancelled).
        """
        from posting.widgets.collection.new_request_modal import (
            NewRequestData,
            NewRequestModal,
        )

        cursor_node = self._tree.cursor_node

        if cursor_node is None:
            parent_node = self._root
        else:
            node_data = cursor_node.data
            if isinstance(node_data, Collection):
                parent_node = cursor_node
            elif isinstance(node_data, RequestModel):
                parent_node = cursor_node.parent or self._root
            else:
                parent_node = self._root

        root_path = self._root_path
        assert root_path is not None, "root should have a path"

        focused_before = self._screen.focused
        self._screen.set_focus(None)

        def _handle_new_request_data(new_request_data: NewRequestData | None) -> None:
            """Callback invoked when modal closes."""
            if new_request_data is None:
                self._screen.set_focus(focused_before)
                patch_callback(None)
                return

            result = RequestService.create_request(
                root_collection=self._root_collection,
                root_path=root_path,
                title=new_request_data.title,
                file_name=new_request_data.file_name,
                description=new_request_data.description,
                directory=new_request_data.directory,
                template=template,
            )

            parent_node_in_tree = self._find_or_create_parent_node(
                new_request_data.directory
            )

            self._screen.set_focus(focused_before)

            patch = TreePatch(
                new_nodes=[(result.request, parent_node_in_tree, result.sibling_index)],
                remove_nodes=[],
                set_open=None,
                select_node=None,
            )
            patch_callback(patch)

        parent_path = parent_node.data.path if parent_node.data else None
        assert parent_path is not None, "parent should have a path"
        await self._app.push_screen(
            NewRequestModal(
                initial_directory=str(
                    parent_path.resolve().relative_to(root_path.resolve())
                ),
                initial_title="" if template is None else template.name,
                initial_description="" if template is None else template.description,
                parent_node=parent_node,
            ),
            callback=_handle_new_request_data,
        )

    def _find_or_create_parent_node(
        self, directory: str
    ) -> TreeNode[CollectionNode]:
        """Find or create tree nodes matching a directory path.

        Note: This DOES mutate the tree (creates collection nodes), but
        that's acceptable because it's structural data structure maintenance,
        not user-visible request node manipulation.
        """
        path_parts = directory.strip(os.path.sep).split(os.path.sep)
        pointer = self._root

        for part in path_parts:
            if part == ".":
                continue

            found = False
            for child in pointer.children:
                if isinstance(child.data, Collection) and child.data.name == part:
                    pointer = child
                    found = True
                    break

            if not found:
                subpath = pointer.data.path / part
                new_collection = Collection(name=part, path=subpath)
                pointer = pointer.add(part, data=new_collection)
                pointer.expand()

        return pointer

    def _quick_duplicate_patch(
        self, request: RequestModel, node: TreeNode[CollectionNode]
    ) -> TreePatch | None:
        """Create patch for quick duplicate (synchronous)."""
        parent_node = node.parent or self._root

        sibling_requests = [
            child.data
            for child in parent_node.children
            if isinstance(child.data, RequestModel)
        ]

        result = RequestService.quick_duplicate_request(request, sibling_requests)

        return TreePatch(
            new_nodes=[(result.request, parent_node, result.sibling_index)],
            remove_nodes=[],
            set_open=None,
            select_node=None,
        )

    def _delete_patch(
        self, request: RequestModel, node: TreeNode[CollectionNode]
    ) -> TreePatch:
        """Create patch for delete (synchronous)."""
        RequestService.delete_request(request)
        return TreePatch(
            new_nodes=[],
            remove_nodes=[node],
            set_open=None,
            select_node=None,
        )

    async def _delete_with_confirmation_flow(
        self,
        request: RequestModel,
        node: TreeNode[CollectionNode],
        patch_callback: Callable[[TreePatch | None], None],
    ) -> None:
        """Run delete flow with confirmation modal (asynchronous)."""
        from posting.widgets.confirmation import ConfirmationModal

        cursor_path = request.path
        collection_root_path = self._root_path

        if not cursor_path or not collection_root_path:
            patch_callback(None)
            return

        if not cursor_path.is_relative_to(collection_root_path):
            path_to_display = cursor_path
        else:
            path_to_display = cursor_path.relative_to(collection_root_path)

        confirmation_message = (
            f"[b]Do you want to delete this request?[/]\n[i]{path_to_display}[/]"
        )

        def deletion_callback(confirmed: bool | None) -> None:
            if confirmed is True:
                patch = self._delete_patch(request, node)
                patch_callback(patch)
            else:
                patch_callback(None)

        await self._app.push_screen(
            ConfirmationModal(confirmation_message, auto_focus="confirm"),
            callback=deletion_callback,
        )

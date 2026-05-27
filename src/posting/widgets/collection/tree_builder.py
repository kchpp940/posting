from __future__ import annotations

from typing import TYPE_CHECKING

from posting.collection import Collection

if TYPE_CHECKING:
    from textual.widgets.tree import TreeNode

    from posting.widgets.collection.browser import CollectionTree
    from posting.widgets.collection.messages import CollectionNode


def populate_tree(tree: CollectionTree, collection: Collection) -> None:
    """Populate a CollectionTree from a Collection data model.

    Recursively walks the collection hierarchy, creating tree nodes
    for each sub-collection and leaf nodes for each request.

    Args:
        tree: The CollectionTree widget to populate.
        collection: The root Collection data model.
    """

    def _add_collection(
        parent_node: TreeNode[CollectionNode], collection: Collection
    ) -> None:
        for request in collection.requests:
            tree.add_request_node(request, parent_node)

        for child_collection in collection.children:
            child_node = parent_node.add(
                child_collection.name, data=child_collection
            )
            _add_collection(child_node, child_collection)

    _add_collection(tree.root, collection)

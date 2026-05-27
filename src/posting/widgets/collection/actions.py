from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from textual.message import Message
from textual.widget import Widget
from textual.widgets.tree import TreeNode

from posting.collection import RequestModel

if TYPE_CHECKING:
    from posting.widgets.collection.messages import CollectionNode
    from posting.widgets.collection.browser import CollectionTree


@dataclass
class RequestCreateRequested(Message):
    """User requested to create a new request."""

    template: RequestModel | None
    tree: Widget

    @property
    def control(self) -> Widget:
        return self.tree


@dataclass
class RequestDuplicateRequested(Message):
    """User requested to duplicate the currently selected request."""

    request: RequestModel
    node: TreeNode[CollectionNode]
    tree: Widget

    @property
    def control(self) -> Widget:
        return self.tree


@dataclass
class RequestQuickDuplicateRequested(Message):
    """User requested to quickly duplicate (no modal) the currently selected request."""

    request: RequestModel
    node: TreeNode[CollectionNode]
    tree: Widget

    @property
    def control(self) -> Widget:
        return self.tree


@dataclass
class RequestDeleteRequested(Message):
    """User requested to delete the currently selected request (no confirmation)."""

    request: RequestModel
    node: TreeNode[CollectionNode]
    tree: Widget

    @property
    def control(self) -> Widget:
        return self.tree


@dataclass
class RequestDeleteWithConfirmationRequested(Message):
    """User requested to delete the currently selected request with confirmation."""

    request: RequestModel
    node: TreeNode[CollectionNode]
    tree: Widget

    @property
    def control(self) -> Widget:
        return self.tree

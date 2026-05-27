from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Union

from textual.message import Message
from textual.widget import Widget
from textual.widgets.tree import TreeNode

from posting.collection import Collection, RequestModel

CollectionNode = Union[Collection, RequestModel]

if TYPE_CHECKING:
    from posting.widgets.collection.browser import CollectionTree


@dataclass
class RequestAdded(Message):
    request: RequestModel
    node: TreeNode[CollectionNode]
    tree: Widget

    @property
    def control(self) -> Widget:
        return self.tree


@dataclass
class RequestSelected(Message):
    request: RequestModel
    node: TreeNode[CollectionNode]
    tree: Widget

    @property
    def control(self) -> Widget:
        return self.tree


@dataclass
class RequestCacheUpdated(Message):
    cached_base_urls: list[str]
    tree: Widget

    @property
    def control(self) -> Widget:
        return self.tree

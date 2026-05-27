from __future__ import annotations

from functools import partial

from rich.style import Style
from rich.text import Text, TextType
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical, VerticalScroll
from textual.geometry import Region
from textual.reactive import Reactive, reactive
from textual.widgets import Static, Tree
from textual.widgets.tree import TreeNode

from posting.collection import Collection, RequestModel
from posting.config import SETTINGS
from posting.help_data import HelpData
from posting.widgets.collection.action_controller import (
    CollectionActionController,
    TreePatch,
)
from posting.widgets.collection.actions import (
    RequestCreateRequested,
    RequestDeleteRequested,
    RequestDeleteWithConfirmationRequested,
    RequestDuplicateRequested,
    RequestQuickDuplicateRequested,
)
from posting.widgets.collection.messages import (
    CollectionNode,
    RequestAdded,
    RequestCacheUpdated,
    RequestSelected,
)
from posting.widgets.collection.services import RequestService
from posting.widgets.collection.tree_builder import populate_tree
from posting.widgets.tree import PostingTree

TOGGLE_STYLE = Style.from_meta({"toggle": True}) + Style(dim=True)
SUFFIX = ".posting.yaml"


class CollectionTree(PostingTree[CollectionNode]):
    """A tree widget for displaying the request collection.

    Responsibilities:
    - Render tree nodes with method colors and selection indicators
    - Handle cursor navigation and node selection
    - Forward user actions (create/duplicate/delete) as messages
    - Manage URL cache for autocomplete
    """

    help = HelpData(
        title="Collection Browser",
        description="""\
Shows all `*.posting.yaml` request files resolved from the specified collection directory.
- Press `ctrl+n` to create a new request at the current cursor location.
- Press `d` to duplicate the request under the cursor (showing the request info modal so you can edit title/description/directory).
- Press `D` (`shift`+`d`) to quickly duplicate the request under the cursor (without showing the request info modal).
- `j` and `k` can be used to navigate the tree.
- `J` and `K` (shift+j and shift+k) jumps between sub-collections.
- `g` and `G` jumps to the top and bottom of the tree, respectively.
- `backspace` deletes the request under the cursor.
- `shift+backspace` deletes the request under the cursor, skipping the confirmation dialog.
Sub-collections cannot be deleted from the UI yet.
""",
    )

    BINDING_GROUP_TITLE = "Collection Browser"

    BINDINGS = [
        Binding("slash", "screen.open_request_search_palette", "Search"),
        Binding(
            "d",
            "duplicate_request",
            "Dupe",
            tooltip="Duplicate the request under the cursor and show the 'New Request' modal to change the name/description.",
        ),
        Binding(
            "D",
            "quick_duplicate_request",
            "Quick Dupe",
            show=False,
            tooltip="Duplicate the request and automatically assign a unique name.",
        ),
        Binding(
            "backspace",
            "delete_request_with_confirmation",
            "Delete",
            tooltip="Delete the request under the cursor.",
        ),
        Binding(
            "shift+backspace",
            "delete_request",
            "Delete",
            show=False,
            tooltip="Delete the collection under the cursor.",
        ),
    ]

    COMPONENT_CLASSES = {
        "node-selected",
    }

    def __init__(
        self,
        label: TextType,
        data: CollectionNode | None = None,
        *,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
        disabled: bool = False,
    ) -> None:
        super().__init__(
            label,
            data,
            name=name,
            id=id,
            classes=classes,
            disabled=disabled,
        )
        self.cached_base_urls: set[str] = set()

    currently_open: Reactive[TreeNode[CollectionNode] | None] = reactive(None)

    def watch_currently_open(self, node: TreeNode[CollectionNode] | None) -> None:
        if node and isinstance(node.data, RequestModel):
            self.post_message(
                RequestSelected(
                    request=node.data,
                    node=node,
                    tree=self,
                )
            )

    def render_label(
        self, node: TreeNode[CollectionNode], base_style: Style, style: Style
    ) -> Text:
        node_label = node._label.copy()
        if node_label.plain.endswith(SUFFIX):
            node_label = Text(node_label.plain[: -len(SUFFIX)], style=node_label.style)

        if not self.is_mounted:
            return node_label

        if node._allow_expand:
            prefix = (
                "▼ " if node.is_expanded else "▶ ",
                base_style + TOGGLE_STYLE,
            )
            node_label.append("/")
            if self._cursor_node is not node:
                node_label.stylize(Style(dim=True, bold=True))
        else:
            theme_vars = self.app.theme_variables
            default_styles = {
                "get": theme_vars.get("text-primary"),
                "post": theme_vars.get("text-success"),
                "put": theme_vars.get("text-warning"),
                "delete": theme_vars.get("text-error"),
                "options": theme_vars.get("text-muted"),
                "head": theme_vars.get("text-muted"),
            }

            method = node.data.method.lower()
            method_style = theme_vars.get(
                f"method-{method}",
                default_styles.get(method),
            )

            open_indicator = ">" if node is self.currently_open else " "
            method = (
                f"{node.data.method[:3]}" if isinstance(node.data, RequestModel) else ""
            )
            node_label = Text.assemble(
                open_indicator,
                Text(method, style=method_style),
                " ",
                node_label,
            )
            prefix = ""

        node_label.stylize(style)

        if node is self.currently_open:
            open_style = self.get_component_rich_style("node-selected")
        else:
            open_style = ""

        text = Text.assemble(
            prefix,
            node_label,
            style=open_style,
        )
        return text

    def scroll_to_line(self, line: int, animate: bool = False) -> None:
        region = Region(0, line, 1, 1)
        self.scroll_to_region(region, animate=animate, force=True)

    def on_mount(self) -> None:
        self.post_message(
            RequestCacheUpdated(
                cached_base_urls=list(self.cached_base_urls),
                tree=self,
            )
        )

    @on(Tree.NodeSelected)
    def on_node_selected(self, event: Tree.NodeSelected[CollectionNode]) -> None:
        event.stop()
        if isinstance(event.node.data, RequestModel):
            self.currently_open = event.node
            self._clear_line_cache()
            self.refresh()

    def cache_request(self, request: RequestModel) -> None:
        """Cache the base URL from a request for autocomplete."""
        if RequestService.cache_base_url(request, self.cached_base_urls):
            self.post_message(
                RequestCacheUpdated(
                    cached_base_urls=list(self.cached_base_urls),
                    tree=self,
                )
            )

    def add_request_node(
        self,
        request: RequestModel,
        parent_node: TreeNode[CollectionNode],
        before: int | None = None,
    ) -> TreeNode[CollectionNode] | None:
        """Add a request node to the tree and cache it.

        This is a pure UI operation used during tree initialization.
        For user-initiated adds, use CollectionBrowser._apply_patch() instead,
        which also posts RequestAdded messages.

        Returns:
            The newly created tree node, or None on failure.
        """
        self.cache_request(request)
        try:
            if before is not None:
                return parent_node.add_leaf(
                    request.name, data=request, before=before
                )
            else:
                return parent_node.add_leaf(request.name, data=request)
        except Exception as e:
            self.notify(
                title="Error adding request.",
                message=f"{e}",
                timeout=3,
            )
            return None

    def action_duplicate_request(self) -> None:
        cursor_node = self.cursor_node
        if cursor_node is None or not isinstance(cursor_node.data, RequestModel):
            return
        self.post_message(
            RequestDuplicateRequested(
                request=cursor_node.data,
                node=cursor_node,
                tree=self,
            )
        )

    def action_quick_duplicate_request(self) -> None:
        cursor_node = self.cursor_node
        if cursor_node is None or not isinstance(cursor_node.data, RequestModel):
            return
        self.post_message(
            RequestQuickDuplicateRequested(
                request=cursor_node.data,
                node=cursor_node,
                tree=self,
            )
        )

    def action_delete_request(self) -> None:
        cursor_node = self.cursor_node
        if cursor_node is None or not isinstance(cursor_node.data, RequestModel):
            return
        self.post_message(
            RequestDeleteRequested(
                request=cursor_node.data,
                node=cursor_node,
                tree=self,
            )
        )

    async def action_delete_request_with_confirmation(self) -> None:
        cursor_node = self.cursor_node
        if cursor_node is None or not isinstance(cursor_node.data, RequestModel):
            return
        self.post_message(
            RequestDeleteWithConfirmationRequested(
                request=cursor_node.data,
                node=cursor_node,
                tree=self,
            )
        )


class RequestPreview(VerticalScroll):
    """A preview widget showing the description of the currently hovered request."""

    request: Reactive[RequestModel | None] = reactive(None)

    def compose(self) -> ComposeResult:
        self.can_focus = False
        yield Static("", markup=False, id="description")

    def watch_request(self, request: RequestModel | None) -> None:
        self.set_class(request is None or not request.description, "hidden")
        if request:
            description = self.query_one("#description", Static)
            description.update(request.description)


class CollectionBrowser(Vertical):
    """Container widget that composes the collection tree and preview.

    Responsibilities:
    - Layout: compose the tree and preview widgets
    - Message forwarding: delegate action messages to the controller
    - Patch application: apply TreePatch objects to the tree UI
    - State display: update preview based on selection/highlight

    The browser is the sole owner of tree UI state. The controller
    produces TreePatch descriptions, and the browser applies them.
    """

    def __init__(
        self,
        collection: Collection | None = None,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
        disabled: bool = False,
    ) -> None:
        super().__init__(name=name, id=id, classes=classes, disabled=disabled)
        self.collection = collection
        self._controller: CollectionActionController | None = None

    def compose(self) -> ComposeResult:
        self.styles.dock = SETTINGS.get().collection_browser.position
        self.border_title = "Collection"
        self.add_class("section")
        collection = self.collection

        yield Static(
            "[i]Collection is empty.[/]\n\nPress [b]ctrl+s[/b] to save the current request.\n\nPress [b]ctrl+h[/b] to toggle this panel.",
            id="empty-collection-label",
        )

        tree = CollectionTree(
            label=collection.name,
            data=collection,
            id="collection-tree",
        )
        tree.guide_depth = 1
        tree.show_root = False
        tree.show_guides = False
        self.border_subtitle = collection.name

        populate_tree(tree, collection)

        tree.root.expand_all()
        tree.cursor_line = 0
        yield tree
        yield RequestPreview()

    def on_mount(self) -> None:
        self._controller = CollectionActionController(self.collection_tree)

    def _apply_patch(self, patch: TreePatch | None) -> None:
        """Apply a TreePatch to the tree UI.

        This is the only place where tree nodes are added/removed.
        The controller produces patches; the browser applies them.
        """
        if patch is None:
            return

        tree = self.collection_tree

        for request, parent_node, sibling_index in patch.new_nodes:
            added_node = tree.add_request_node(request, parent_node, sibling_index)
            if added_node is None:
                continue
            self.post_message(RequestAdded(request, parent_node, tree))
            tree.currently_open = added_node
            tree.select_node(added_node)
            self.call_after_refresh(
                partial(tree.scroll_to_node, added_node, animate=False)
            )

        for node in patch.remove_nodes:
            node.remove()
            self._clear_line_cache()

    @on(RequestAdded)
    def on_request_added(self, event: RequestAdded) -> None:
        self.query_one("#empty-collection-label").display = (
            len(event.tree.root.children) == 0
        )

    @on(RequestSelected)
    def on_request_selected(self, event: RequestSelected) -> None:
        if isinstance(event.node.data, RequestModel):
            self.request_preview.request = event.node.data

    @on(Tree.NodeHighlighted)
    def on_node_highlighted(self, event: Tree.NodeHighlighted[CollectionNode]) -> None:
        node_data = event.node.data
        if isinstance(node_data, RequestModel):
            self.request_preview.request = node_data
        else:
            self.request_preview.request = None

        self.set_timer(
            0.05,
            partial(self.collection_tree.scroll_to_node, event.node, animate=False),
        )

    @on(RequestCreateRequested)
    async def on_request_create_requested(
        self, event: RequestCreateRequested
    ) -> None:
        if self._controller:
            await self._controller.handle_create(event, self._apply_patch)

    @on(RequestDuplicateRequested)
    async def on_request_duplicate_requested(
        self, event: RequestDuplicateRequested
    ) -> None:
        if self._controller:
            await self._controller.handle_duplicate(event, self._apply_patch)

    @on(RequestQuickDuplicateRequested)
    def on_request_quick_duplicate_requested(
        self, event: RequestQuickDuplicateRequested
    ) -> None:
        if self._controller:
            patch = self._controller.handle_quick_duplicate(event)
            self._apply_patch(patch)

    @on(RequestDeleteRequested)
    def on_request_delete_requested(self, event: RequestDeleteRequested) -> None:
        if self._controller:
            patch = self._controller.handle_delete(event)
            self._apply_patch(patch)

    @on(RequestDeleteWithConfirmationRequested)
    async def on_request_delete_with_confirmation_requested(
        self, event: RequestDeleteWithConfirmationRequested
    ) -> None:
        if self._controller:
            await self._controller.handle_delete_with_confirmation(
                event, self._apply_patch
            )

    def update_currently_open_node(self, request_model: RequestModel) -> None:
        currently_open = self.collection_tree.currently_open
        if currently_open is not None and isinstance(currently_open.data, RequestModel):
            currently_open.data = request_model
            currently_open.set_label(request_model.name or "")
            self.collection_tree.cache_request(request_model)
            currently_open.refresh()
            if currently_open is self.collection_tree.cursor_node:
                self.request_preview.request = request_model

    @property
    def request_preview(self) -> RequestPreview:
        return self.query_one(RequestPreview)

    @property
    def collection_tree(self) -> CollectionTree:
        return self.query_one(CollectionTree)

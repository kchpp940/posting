from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Label, RadioButton, RadioSet, Static

from posting.collection import Collection
from posting.collection_organizer import (
    OrganizePreview,
    OrganizeStrategy,
    execute_organize,
    generate_organize_preview,
    remove_empty_directories,
    resolve_conflicts,
)


@dataclass
class OrganizeResult:
    success: bool
    moved_count: int
    collection_path: Path


strategy_labels: dict[OrganizeStrategy, str] = {
    "tag": "By Tag",
    "method": "By HTTP Method",
    "host": "By Host",
    "original": "Original Directory Structure",
}

strategy_descriptions: dict[OrganizeStrategy, str] = {
    "tag": "Group requests by tag extracted from description (e.g., 'tag: users')",
    "method": "Group requests by HTTP method (GET, POST, PUT, DELETE, etc.)",
    "host": "Group requests by the host/domain of the request URL",
    "original": "Restore requests to their original directory structure from import",
}


class OrganizeModal(ModalScreen[OrganizeResult | None]):
    DEFAULT_CSS = """
    OrganizeModal {
        align: center middle;
    }

    #organize-dialog {
        width: 85%;
        height: 85%;
        max-width: 90;
        max-height: 40;
        background: $surface;
        border: thick $border;
        border-title-color: $text;
        padding: 1 2;
    }

    #strategy-container {
        height: auto;
        margin-bottom: 1;
    }

    #strategy-description {
        height: 2;
        color: $text-muted;
        margin: 0 0 1 0;
    }

    #preview-container {
        height: 1fr;
        border: solid $border;
        margin-bottom: 1;
        padding: 1;
    }

    #preview-title {
        color: $text;
        margin-bottom: 1;
    }

    #preview-content {
        height: 1fr;
        overflow-y: auto;
    }

    .preview-item {
        padding: 0 1;
        height: 1;
    }

    .conflict {
        color: $error;
    }

    #button-row {
        height: 3;
        align: right middle;
    }

    Button {
        margin-left: 1;
        min-width: 12;
    }

    RadioSet {
        height: auto;
    }

    RadioButton {
        height: 1;
    }
    """

    def __init__(self, collection: Collection) -> None:
        super().__init__()
        self.collection = collection
        self.current_preview: OrganizePreview | None = None
        self.current_strategy: OrganizeStrategy = "tag"

    def compose(self) -> ComposeResult:
        with Vertical(id="organize-dialog") as dialog:
            dialog.border_title = "Organize Collection"

            yield Label("Select organization strategy:", id="strategy-label")

            with RadioSet(id="strategy-container"):
                for strategy, label in strategy_labels.items():
                    yield RadioButton(
                        label, value=(strategy == self.current_strategy), id=strategy
                    )

            yield Static(
                strategy_descriptions[self.current_strategy],
                id="strategy-description",
            )

            with Vertical(id="preview-container"):
                yield Label("Preview:", id="preview-title")
                yield VerticalScroll(id="preview-content")

            with Horizontal(id="button-row"):
                yield Button("Cancel", id="cancel-btn", variant="default")
                yield Button("Auto-resolve", id="resolve-btn", variant="warning")
                yield Button("Organize", id="organize-btn", variant="primary")

    def on_mount(self) -> None:
        self._update_preview()

    @on(RadioSet.Changed)
    def on_strategy_changed(self, event: RadioSet.Changed) -> None:
        button = event.pressed
        if button and button.id:
            self.current_strategy = button.id  # type: ignore[assignment]
            self.query_one("#strategy-description", Static).update(
                strategy_descriptions[self.current_strategy]
            )
            self._update_preview()

    @on(Button.Pressed, "#cancel-btn")
    def on_cancel(self, event: Button.Pressed) -> None:
        self.dismiss(None)

    @on(Button.Pressed, "#resolve-btn")
    def on_resolve(self, event: Button.Pressed) -> None:
        if self.current_preview and self.current_preview.has_conflicts:
            resolve_conflicts(self.current_preview)
            self._update_preview_display()

    @on(Button.Pressed, "#organize-btn")
    def on_organize(self, event: Button.Pressed) -> None:
        if not self.current_preview:
            return

        if self.current_preview.has_conflicts:
            self.notify(
                "Please resolve conflicts first or use Auto-resolve.",
                severity="warning",
                timeout=3,
            )
            return

        results = execute_organize(self.current_preview, self.collection)
        remove_empty_directories(self.collection.path)

        self.dismiss(
            OrganizeResult(
                success=True,
                moved_count=len(results),
                collection_path=self.collection.path,
            )
        )

    def _update_preview(self) -> None:
        self.current_preview = generate_organize_preview(
            self.collection, self.current_strategy
        )
        self._update_preview_display()

    def _update_preview_display(self) -> None:
        preview = self.current_preview
        if not preview:
            return

        content = self.query_one("#preview-content", VerticalScroll)
        content.clear()

        if preview.total_moves == 0:
            content.mount(
                Static(
                    Text.from_markup(
                        "[dim]All requests are already in the correct location.[/]"
                    )
                )
            )
            self.query_one("#organize-btn", Button).disabled = True
            self.query_one("#resolve-btn", Button).disabled = True
            return

        self.query_one("#organize-btn", Button).disabled = preview.has_conflicts
        self.query_one("#resolve-btn", Button).disabled = not preview.has_conflicts

        collection_root = self.collection.path

        for op in preview.operations:
            try:
                old_rel = op.old_path.relative_to(collection_root)
                new_rel = op.new_path.relative_to(collection_root)
            except ValueError:
                old_rel = op.old_path.name
                new_rel = op.new_path.name

            if op.conflict:
                icon = "⚠️  "
                style = "conflict"
                suffix = " [conflict]"
            else:
                icon = "→ "
                style = ""
                suffix = ""

            line = Text.assemble(
                (icon, style),
                (str(old_rel), "text-muted"),
                (" → ", "text"),
                (str(new_rel), style),
                (suffix, style),
            )
            content.mount(Static(line, classes="preview-item"))

        if preview.has_conflicts:
            conflict_label = Text.assemble(
                ("\n", ""),
                (
                    f"⚠️  {len(preview.conflicts)} conflict(s) detected. "
                    "Use 'Auto-resolve' to rename conflicting files.",
                    "error",
                ),
            )
            content.mount(Static(conflict_label, classes="preview-item"))

        summary = Text.assemble(
            ("\n", ""),
            (
                f"Total: {preview.total_moves} file(s) will be moved.",
                "text-muted",
            ),
        )
        content.mount(Static(summary, classes="preview-item"))

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.widgets import Button, DataTable, Label

from posting.collection import ResponseExample
from posting.widgets.datatable import PostingDataTable

if TYPE_CHECKING:
    pass


def _format_timestamp(dt: datetime) -> str:
    """Render a datetime as a short, readable string.

    We prefer ISO format with second precision and no timezone since the
    examples are captured in naive UTC (see `ResponseExample.created_at`).
    """
    try:
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return str(dt)


LATEST_ROW_KEY = "__latest__"
"""Special key used to identify the "latest response" row in the examples table."""


class ResponseExamples(Vertical):
    """Displays the saved response examples for the currently open request.

    The widget contains a table of examples (name, status, timestamp) plus
    a small row of action buttons. The table always includes a "latest
    response" pseudo-row so that the user can see at a glance whether they
    are viewing the latest live response or a saved example, and can
    toggle between them.
    """

    DEFAULT_CSS = """\
ResponseExamples {
    & > Label {
        padding: 0 1;
        height: 1;
    }

    & ResponseExamplesTable {
        height: 1fr;
    }

    & #response-examples-toolbar {
        height: 1;
        margin-top: 1;

        & > Button {
            margin-right: 1;
        }
    }
}
"""

    BINDINGS = [
        Binding(
            "enter",
            "view_selected",
            "View selected",
            show=False,
        ),
        Binding(
            "l",
            "view_latest",
            "View latest",
            show=False,
        ),
        Binding(
            "delete",
            "remove_selected_example",
            "Delete example",
            show=False,
        ),
    ]

    @dataclass
    class ExampleSelected(Message):
        """Posted when the user selects a saved example from the list."""

        example: ResponseExample
        control: "ResponseExamples"

        @property
        def sender(self) -> "ResponseExamples":
            return self.control

    @dataclass
    class ShowLatestRequested(Message):
        """Posted when the user wants to return to the latest live response."""

        control: "ResponseExamples"

        @property
        def sender(self) -> "ResponseExamples":
            return self.control

    @dataclass
    class DeleteExampleRequested(Message):
        """Posted when the user wants to delete a specific saved example."""

        example: ResponseExample
        control: "ResponseExamples"

        @property
        def sender(self) -> "ResponseExamples":
            return self.control

    def __init__(
        self,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
        disabled: bool = False,
    ) -> None:
        super().__init__(name=name, id=id, classes=classes, disabled=disabled)
        self._examples: list[ResponseExample] = []
        self._viewing_latest: bool = True
        self._viewed_example: ResponseExample | None = None

    def compose(self) -> ComposeResult:
        yield Label("Saved response examples", id="response-examples-title")
        yield ResponseExamplesTable()
        with Horizontal(id="response-examples-toolbar"):
            yield Button("View selected", id="view-example-btn")
            yield Button("Show latest", id="show-latest-btn")
            yield Button("Delete example", id="delete-example-btn")

    def on_mount(self) -> None:
        self.table.add_columns("Name", "Status", "Captured")
        self.table.cursor_type = "row"
        self.table.zebra_stripes = True
        self.table.loading = True
        self.refresh_table()
        self.table.loading = False

    # --- Public API ---------------------------------------------------------

    def refresh_examples(self, examples: list[ResponseExample]) -> None:
        """Replace the displayed list of examples and preserve current view.

        If the user is currently viewing a saved example, we try to keep
        viewing that example (by identity) after the list is refreshed. If
        the example no longer exists (e.g. it was deleted), we fall back
        to viewing the latest response.
        """
        previous_example = self._viewed_example
        self._examples = list(examples)

        if not self._viewing_latest and previous_example is not None:
            still_exists = any(
                self._is_same_example(previous_example, ex) for ex in self._examples
            )
            if still_exists:
                # Re-find the example in the new list (in case it was updated)
                updated = next(
                    (
                        ex
                        for ex in self._examples
                        if self._is_same_example(previous_example, ex)
                    ),
                    None,
                )
                if updated is not None:
                    self._viewed_example = updated
                else:
                    self._viewing_latest = True
                    self._viewed_example = None
            else:
                self._viewing_latest = True
                self._viewed_example = None

        self.refresh_table()

    def set_viewing_latest(self) -> None:
        """Mark the current view as the latest live response.

        This updates the visual indicator in the table (▶ next to "latest
        response") and clears any previously viewed example. It does NOT
        modify the underlying response data.
        """
        self._viewing_latest = True
        self._viewed_example = None
        self._update_row_styles()

    def set_viewing_example(self, example: ResponseExample) -> None:
        """Mark the current view as a specific saved example.

        This updates the visual indicator (▶ next to the example name)
        and remembers which example is being viewed. It does NOT modify
        the latest response data.
        """
        self._viewing_latest = False
        self._viewed_example = example
        self._update_row_styles()

    # --- Internal helpers ---------------------------------------------------

    def refresh_table(self) -> None:
        """Rebuild the table rows, always including a "latest response" row."""
        table = self.table
        table.clear()

        latest_name = Text.from_markup("[bold]Latest response[/]")
        if self._viewing_latest:
            latest_name = Text("▶ ") + latest_name
        else:
            latest_name = Text("  ") + latest_name

        table.add_row(latest_name, "", "", key=LATEST_ROW_KEY)

        for example in self._examples:
            name_text = Text(example.name or "(unnamed)")
            if not self._viewing_latest and self._viewed_example is not None:
                if self._is_same_example(example, self._viewed_example):
                    name_text = Text("▶ ") + name_text
                else:
                    name_text = Text("  ") + name_text
            else:
                name_text = Text("  ") + name_text

            status = f"{example.status_code} {example.reason_phrase}".strip()
            captured = _format_timestamp(example.created_at)
            table.add_row(name_text, status, captured)

        self._update_row_styles()

    def _update_row_styles(self) -> None:
        """Highlight the currently-viewed row in the table."""
        table = self.table
        for row_key in table.rows:
            table.remove_row_class(row_key, "current-view")

        if self._viewing_latest:
            table.add_row_class(LATEST_ROW_KEY, "current-view")
        elif self._viewed_example is not None:
            for idx, example in enumerate(self._examples):
                if self._is_same_example(example, self._viewed_example):
                    row_key = self.table.get_row_key_at(idx + 1)  # +1 for latest row
                    if row_key is not None:
                        table.add_row_class(row_key, "current-view")
                    break

    @staticmethod
    def _is_same_example(a: ResponseExample, b: ResponseExample) -> bool:
        """Check whether two ResponseExample instances refer to the same
        saved example.

        We cannot use Python identity since examples may be reloaded from
        disk or reconstructed after a save operation. Instead we compare
        the triple (name, created_at, status_code) which is unique enough
        for our purposes.
        """
        return (
            a.name == b.name
            and a.created_at == b.created_at
            and a.status_code == b.status_code
        )

    def selected_example(self) -> ResponseExample | None:
        """Return the currently selected example (if any).

        Returns None if the "latest response" row is selected or if there
        is no selection.
        """
        if self.table.row_count == 0:
            return None
        try:
            row_index = self.table.cursor_coordinate.row
        except Exception:
            return None
        if row_index <= 0 or row_index > len(self._examples):
            return None
        return self._examples[row_index - 1]  # -1 because row 0 is "latest"

    @property
    def table(self) -> "ResponseExamplesTable":
        return self.query_one(ResponseExamplesTable)

    # --- Actions ------------------------------------------------------------

    def action_view_selected(self) -> None:
        row_key = self.table.cursor_row
        if row_key == LATEST_ROW_KEY:
            self.post_message(self.ShowLatestRequested(self))
        else:
            example = self.selected_example()
            if example is not None:
                self.post_message(self.ExampleSelected(example, self))

    def action_view_latest(self) -> None:
        self.post_message(self.ShowLatestRequested(self))

    def action_remove_selected_example(self) -> None:
        example = self.selected_example()
        if example is not None:
            self.post_message(self.DeleteExampleRequested(example, self))

    # --- Event handlers -----------------------------------------------------

    @on(Button.Pressed, "#view-example-btn")
    def _on_view_example_pressed(self) -> None:
        self.action_view_selected()

    @on(Button.Pressed, "#show-latest-btn")
    def _on_show_latest_pressed(self) -> None:
        self.action_view_latest()

    @on(Button.Pressed, "#delete-example-btn")
    def _on_delete_example_pressed(self) -> None:
        self.action_remove_selected_example()

    @on(DataTable.RowSelected, "#response-examples-table")
    def _on_row_selected(self, event: DataTable.RowSelected) -> None:
        row_key = event.row_key
        if row_key.value == LATEST_ROW_KEY:
            self.post_message(self.ShowLatestRequested(self))
        else:
            example = self.selected_example()
            if example is not None:
                self.post_message(self.ExampleSelected(example, self))


class ResponseExamplesTable(PostingDataTable):
    """Data table used for listing saved response examples.

    The "current-view" row class highlights whichever row corresponds to
    the response currently displayed in the response area.
    """

    DEFAULT_ID = "response-examples-table"
    DEFAULT_CSS = """
    ResponseExamplesTable {
        & .current-view {
            background: $primary-darken-2;
            text-style: bold;
        }
    }
    """

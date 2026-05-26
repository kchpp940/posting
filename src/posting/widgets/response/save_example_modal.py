from __future__ import annotations

from dataclasses import dataclass

from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, VerticalScroll
from textual.screen import ModalScreen
from textual.validation import Length
from textual.widgets import Button, Footer, Input, Label

from posting.widgets.input import PostingInput


@dataclass
class SaveExampleData:
    """Data returned from the save example modal."""

    name: str
    """The name of the example."""

    overwrite: bool
    """If True, overwrite an existing example with the same name."""


class SaveExampleModal(ModalScreen[SaveExampleData | None]):
    """A modal for saving a response example with a name.

    The user can choose a name for the example. If an example with the same
    name already exists, the user is explicitly prompted to either:
      * Overwrite the existing example, or
      * Save as a new example (choose a different name)
    """

    CSS = """
    SaveExampleModal {
        align: center middle;
        & Input {
            margin-bottom: 1;
            width: 1fr;
        }
        & Horizontal {
            height: 2;
        }
        & Button {
            width: 1fr;
        }
        & .form-label-row {
            height: 1;
        }
        & #name-error-label {
            display: none;
        }
        & #conflict-title {
            margin-bottom: 1;
            color: $text-warning;
        }
    }
    """

    AUTO_FOCUS = "#name-input"
    BINDINGS = [
        Binding("escape", "close_screen", "Cancel"),
        Binding("ctrl+s,alt+enter", "save_example", "Save"),
    ]

    def __init__(
        self,
        initial_name: str = "",
        has_existing_with_same_name: bool = False,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
    ) -> None:
        super().__init__(name, id, classes)
        self._initial_name = initial_name
        self._has_existing_with_same_name = has_existing_with_same_name

    def compose(self) -> ComposeResult:
        with VerticalScroll(classes="modal-body") as vs:
            vs.can_focus = False
            vs.border_title = "Save response example"

            with Horizontal(classes="form-label-row"):
                yield Label("Example name")
                yield Label(
                    "Must not be empty", id="name-error-label", classes="error-label"
                )

            yield PostingInput(
                self._initial_name,
                placeholder="Enter a name for this example",
                validators=[
                    Length(minimum=1, failure_description="Name cannot be empty")
                ],
                id="name-input",
            )

            if self._has_existing_with_same_name:
                yield Label(
                    f"An example named '{self._initial_name}' already exists.",
                    id="conflict-title",
                )
                yield Button.warning(
                    "Overwrite existing example", id="overwrite-button"
                )
                yield Button.success(
                    "Save as new (rename first)", id="save-new-button"
                )
            else:
                yield Button.success("Save example", id="save-button")

        yield Footer(show_command_palette=False)

    def action_close_screen(self) -> None:
        self.dismiss(None)

    @on(Input.Submitted)
    def on_input_submitted(self, event: Input.Submitted) -> None:
        # If there's a conflict, require an explicit choice from the user
        if self._has_existing_with_same_name:
            name = self.name_input.value.strip()
            if name == self._initial_name:
                # Still the same name - require button click
                self.notify(
                    "Choose an action: Overwrite or rename first.",
                    severity="warning",
                    timeout=3,
                )
                return
            # User changed the name - treat as save as new
        self._validate_and_save(overwrite=False)

    @on(Input.Changed, selector="#name-input")
    def on_name_changed(self, event: Input.Changed) -> None:
        """Update the conflict state if the user changes the name."""
        new_name = event.value.strip()
        if self._has_existing_with_same_name and new_name != self._initial_name:
            # Hide conflict UI and show the simple save button
            try:
                self.query_one("#conflict-title", Label).remove()
                self.query_one("#overwrite-button", Button).remove()
                self.query_one("#save-new-button", Button).remove()
                self.mount(
                    Button.success("Save example", id="save-button"),
                    after="#name-input",
                )
                self._has_existing_with_same_name = False
            except Exception:
                pass

    @on(Button.Pressed, "#save-button")
    def on_save_pressed(self, event: Button.Pressed) -> None:
        self._validate_and_save(overwrite=False)

    @on(Button.Pressed, "#save-new-button")
    def on_save_new_pressed(self, event: Button.Pressed) -> None:
        self._validate_and_save(overwrite=False)

    @on(Button.Pressed, "#overwrite-button")
    def on_overwrite_pressed(self, event: Button.Pressed) -> None:
        self._validate_and_save(overwrite=True)

    def action_save_example(self) -> None:
        # For the keyboard shortcut, default to saving as new unless
        # the user has explicitly chosen overwrite via button.
        self._validate_and_save(overwrite=False)

    def _validate_and_save(self, overwrite: bool) -> None:
        name_input = self.name_input
        validation_result = name_input.validate(name_input.value)

        name_error_label = self.query_one("#name-error-label", Label)
        if validation_result is not None and not validation_result.is_valid:
            description = validation_result.failures[0].description
            if description is not None:
                name_error_label.update(description)
            name_error_label.display = "block"
            return
        else:
            name_error_label.display = "none"

        name = name_input.value.strip()
        if not name:
            name_error_label.update("Name cannot be empty")
            name_error_label.display = "block"
            return

        self.dismiss(SaveExampleData(name=name, overwrite=overwrite))

    @property
    def name_input(self) -> Input:
        return self.query_one("#name-input", Input)

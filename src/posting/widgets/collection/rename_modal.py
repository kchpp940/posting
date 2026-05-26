from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, VerticalScroll
from textual.screen import ModalScreen
from textual.validation import Length, ValidationResult, Validator
from textual.widgets import Button, Footer, Input, Label

from posting.files import is_valid_filename, request_file_exists
from posting.save_request import FILE_SUFFIX, generate_request_filename
from posting.widgets.input import PostingInput

if TYPE_CHECKING:
    from posting.collection import RequestModel


@dataclass
class RenameResult:
    """Result of a rename operation."""

    new_name: str
    new_filename: str
    new_directory: str


class FileNameValidator(Validator):
    def validate(self, value: str) -> ValidationResult:
        return (
            self.success()
            if is_valid_filename(value)
            else self.failure("Invalid file name")
        )


class DirectoryValidator(Validator):
    def validate(self, value: str) -> ValidationResult:
        def is_valid_directory(value: str) -> bool:
            if ".." in value or value.startswith("/") or ":" in value:
                return False
            return True

        return (
            self.success()
            if is_valid_directory(value)
            else self.failure("Invalid directory")
        )


class RenameModal(ModalScreen[RenameResult | None]):
    """Modal for renaming or moving a request."""

    CSS = """
    RenameModal {
        align: center middle;
    }

    .modal-body {
        width: 60;
        max-width: 90%;
        height: auto;
        max-height: 90%;
        background: $surface;
        border: thick $border;
        border-title-color: $text;
        padding: 1 2;
    }

    .form-label-row {
        height: 1;
        margin-bottom: 0;
    }

    .error-label {
        color: $text-error;
        dock: right;
        display: none;
    }

    Input, PostingInput {
        margin-bottom: 1;
        width: 1fr;
    }

    Horizontal {
        height: 2;
    }

    Button {
        width: 1fr;
    }

    #file-suffix-label {
        width: auto;
        height: 1;
        background: $surface;
        color: $text-muted;
    }
    """

    AUTO_FOCUS = "#name-input"
    BINDINGS = [
        Binding("escape", "close_screen", "Cancel"),
        Binding("ctrl+n,alt+enter", "confirm", "Confirm"),
    ]

    def __init__(
        self,
        request: "RequestModel",
        collection_root: Path,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
    ) -> None:
        super().__init__(name, id, classes)
        self.request = request
        self.collection_root = collection_root
        self._generated_filename = ""
        self._original_path = request.path if request.path else None

    def compose(self) -> ComposeResult:
        with VerticalScroll(classes="modal-body") as vs:
            vs.can_focus = False
            vs.border_title = "Rename/Move Request"

            with Horizontal(classes="form-label-row"):
                yield Label("Request name")
                yield Label(
                    "Must not be empty", id="name-error-label", classes="error-label"
                )

            yield PostingInput(
                self.request.name,
                placeholder="Enter request name",
                validators=[
                    Length(minimum=1, failure_description="Name cannot be empty")
                ],
                id="name-input",
            )

            with Horizontal(classes="form-label-row"):
                yield Label("File name [dim]optional[/]")
                yield Label(
                    "Not valid", id="file-name-error-label", classes="error-label"
                )

            with Horizontal():
                if self._original_path:
                    current_filename = self._original_path.stem
                else:
                    current_filename = generate_request_filename(self.request.name)
                filename_input = PostingInput(
                    current_filename,
                    placeholder="Enter file name",
                    id="file-name-input",
                    validators=[FileNameValidator()],
                )
                filename_input.valid_empty = True
                yield filename_input
                yield Label(".posting.yaml", id="file-suffix-label")

            with Horizontal(classes="form-label-row"):
                yield Label("Directory [dim]optional[/]")
                yield Label(
                    "Not valid", id="directory-error-label", classes="error-label"
                )

            directory_value = ""
            if self._original_path:
                try:
                    directory_value = str(
                        self._original_path.parent.relative_to(self.collection_root)
                    )
                except ValueError:
                    directory_value = ""
            yield PostingInput(
                directory_value,
                placeholder="Enter directory path (empty for root)",
                id="directory-input",
                validators=[DirectoryValidator()],
            )

            yield Button.success("Confirm", id="confirm-button")

        yield Footer(show_command_palette=False)

    def action_close_screen(self) -> None:
        self.dismiss(None)

    def action_confirm(self) -> None:
        self.validate_and_confirm()

    @on(Input.Changed, selector="#name-input")
    def on_name_changed(self, event: Input.Changed) -> None:
        value = event.value
        self._generated_filename = generate_request_filename(value)
        file_name_input = self.file_name_input
        if not file_name_input.value:
            file_name_input.placeholder = self._generated_filename
            file_name_input.refresh()

    @on(Input.Submitted)
    @on(Button.Pressed, selector="#confirm-button")
    def on_confirm(self, event: Input.Submitted | Button.Pressed) -> None:
        self.validate_and_confirm()

    def validate_and_confirm(self) -> None:
        name_input = self.name_input
        file_name_input = self.file_name_input
        directory_input = self.directory_input

        name_validation_result = name_input.validate(name_input.value)
        file_name_validation_result = file_name_input.validate(file_name_input.value)
        directory_validation_result = directory_input.validate(directory_input.value)

        name_error_label = self.query_one("#name-error-label", Label)
        if name_validation_result is not None and not name_validation_result.is_valid:
            description = name_validation_result.failures[0].description
            if description is not None:
                name_error_label.update(description)
            name_error_label.display = "block"
            return
        else:
            name_error_label.display = "none"

        file_name_error_label = self.query_one("#file-name-error-label", Label)
        if (
            file_name_validation_result is not None
            and not file_name_validation_result.is_valid
        ):
            description = file_name_validation_result.failures[0].description
            if description is not None:
                file_name_error_label.update(description)
            file_name_error_label.display = "block"
            return
        else:
            file_name_error_label.display = "none"

        directory_error_label = self.query_one("#directory-error-label", Label)
        if (
            directory_validation_result is not None
            and not directory_validation_result.is_valid
        ):
            description = directory_validation_result.failures[0].description
            if description is not None:
                directory_error_label.update(description)
            directory_error_label.display = "block"
            return
        else:
            directory_error_label.display = "none"

        file_name = file_name_input.value
        new_name = name_input.value
        directory = directory_input.value

        if not file_name:
            file_name = self._generated_filename
        file_name += FILE_SUFFIX

        target_dir = self.collection_root / directory if directory else self.collection_root
        new_path = target_dir / file_name

        if new_path != self._original_path and request_file_exists(file_name, target_dir):
            self.notify(
                "A request with this file name already exists in the target directory.",
                severity="error",
            )
            return

        self.dismiss(
            RenameResult(
                new_name=new_name,
                new_filename=file_name,
                new_directory=directory,
            )
        )

    @property
    def name_input(self) -> Input:
        return self.query_one("#name-input", Input)

    @property
    def file_name_input(self) -> Input:
        return self.query_one("#file-name-input", Input)

    @property
    def directory_input(self) -> Input:
        return self.query_one("#directory-input", Input)

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.screen import ModalScreen
from textual.validation import Length
from textual.widgets import Button, Input, Label
from textual.widgets import Select as TextualSelect

from posting.collection import Preset
from posting.widgets.select import PostingSelect

if TYPE_CHECKING:
    pass


@dataclass
class PresetNameData:
    name: str


class PresetNameModal(ModalScreen[PresetNameData | None]):
    """Modal for entering a name when saving a new preset."""

    CSS = """
    PresetNameModal {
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
        & .error-label {
            color: $text-error;
            dock: right;
        }
        & .form-label-row {
            height: 1;
        }
        & #name-error-label {
            display: none;
        }
    }
    """

    AUTO_FOCUS = "#preset-name-input"
    BINDINGS = [
        Binding("escape", "close_screen", "Cancel"),
        Binding("ctrl+enter,alt+enter", "save_preset", "Save"),
    ]

    def __init__(
        self,
        initial_name: str = "",
        existing_names: list[str] | None = None,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
    ) -> None:
        super().__init__(name, id, classes)
        self._initial_name = initial_name
        self._existing_names = set(existing_names or [])

    def compose(self) -> ComposeResult:
        from textual.containers import VerticalScroll

        with VerticalScroll(classes="modal-body") as vs:
            vs.can_focus = False
            vs.border_title = "Save preset"

            with Horizontal(classes="form-label-row"):
                yield Label("Preset name")
                yield Label(
                    "Must not be empty",
                    id="name-error-label",
                    classes="error-label",
                )

            yield Input(
                self._initial_name,
                placeholder="Enter a name for this preset",
                validators=[
                    Length(minimum=1, failure_description="Name cannot be empty")
                ],
                id="preset-name-input",
            )

            yield Button.success("Save preset", id="save-preset-button")

    def action_close_screen(self) -> None:
        self.dismiss(None)

    @on(Input.Submitted)
    @on(Button.Pressed, selector="#save-preset-button")
    def on_save(self, event: Input.Submitted | Button.Pressed) -> None:
        self.validate_and_save()

    def action_save_preset(self) -> None:
        self.validate_and_save()

    def validate_and_save(self) -> None:
        name_input = self.name_input
        validation_result = name_input.validate(name_input.value)
        error_label = self.query_one("#name-error-label", Label)

        if validation_result is not None and not validation_result.is_valid:
            description = validation_result.failures[0].description
            if description is not None:
                error_label.update(description)
            error_label.display = "block"
            return

        name = name_input.value.strip()
        if not name:
            error_label.update("Name cannot be empty")
            error_label.display = "block"
            return

        if name in self._existing_names:
            error_label.update("A preset with this name already exists")
            error_label.display = "block"
            return

        error_label.display = "none"
        self.dismiss(PresetNameData(name=name))

    @property
    def name_input(self) -> Input:
        return self.query_one("#preset-name-input", Input)


class PresetEditor(Vertical):
    """Widget for managing and switching between request parameter presets."""

    @dataclass
    class PresetChanged(Message):
        """Emitted when a different preset is selected."""

        preset: Preset | None
        editor: "PresetEditor"

        @property
        def control(self) -> "PresetEditor":
            return self.editor

    @dataclass
    class PresetSaveRequested(Message):
        """Emitted when the user wants to save the current state as a preset."""

        preset_name: str
        editor: "PresetEditor"

        @property
        def control(self) -> "PresetEditor":
            return self.editor

    @dataclass
    class PresetDeleteRequested(Message):
        """Emitted when the user wants to delete the currently selected preset."""

        preset_name: str
        editor: "PresetEditor"

        @property
        def control(self) -> "PresetEditor":
            return self.editor

    def __init__(
        self,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
        disabled: bool = False,
    ) -> None:
        super().__init__(name=name, id=id, classes=classes, disabled=disabled)
        self._presets: list[Preset] = []
        self._current_preset_name: str | None = None

    def compose(self) -> ComposeResult:
        with Horizontal(id="preset-row"):
            yield Label("Preset:", id="preset-label")
            yield PostingSelect[str](
                [],
                prompt="No presets",
                allow_blank=True,
                id="preset-select",
            )
            yield Button("💾 Save", id="save-preset-btn", variant="primary")
            yield Button("🗑️ Delete", id="delete-preset-btn", variant="error")

    def on_mount(self) -> None:
        self.delete_button.disabled = True

    @on(TextualSelect.Changed, selector="#preset-select")
    def on_preset_changed(self, event: TextualSelect.Changed) -> None:
        event.stop()
        if event.value is TextualSelect.BLANK:
            self._current_preset_name = None
            self.delete_button.disabled = True
            self.post_message(self.PresetChanged(preset=None, editor=self))
            return

        preset_name = str(event.value)
        self._current_preset_name = preset_name
        self.delete_button.disabled = False

        preset = self._get_preset_by_name(preset_name)
        if preset is not None:
            self.post_message(self.PresetChanged(preset=preset, editor=self))

    @on(Button.Pressed, selector="#save-preset-btn")
    def on_save_preset_clicked(self, event: Button.Pressed) -> None:
        event.stop()
        self._prompt_for_preset_name()

    @on(Button.Pressed, selector="#delete-preset-btn")
    def on_delete_preset_clicked(self, event: Button.Pressed) -> None:
        event.stop()
        if self._current_preset_name is not None:
            self.post_message(
                self.PresetDeleteRequested(
                    preset_name=self._current_preset_name, editor=self
                )
            )

    def _prompt_for_preset_name(self) -> None:
        existing_names = [p.name for p in self._presets]

        def handle_result(result: PresetNameData | None) -> None:
            if result is not None:
                self.post_message(
                    self.PresetSaveRequested(
                        preset_name=result.name, editor=self
                    )
                )

        self.app.push_screen(
            PresetNameModal(existing_names=existing_names),
            handle_result,
        )

    def set_presets(self, presets: list[Preset]) -> None:
        """Replace the list of presets and refresh the dropdown."""
        self._presets = presets
        self._refresh_select_options()

    def add_or_update_preset(self, preset: Preset) -> None:
        """Add a new preset or update an existing one by name."""
        for i, existing in enumerate(self._presets):
            if existing.name == preset.name:
                self._presets[i] = preset
                break
        else:
            self._presets.append(preset)
        self._refresh_select_options(selected_name=preset.name)

    def remove_preset(self, preset_name: str) -> None:
        """Remove a preset by name."""
        self._presets = [p for p in self._presets if p.name != preset_name]
        if self._current_preset_name == preset_name:
            self._current_preset_name = None
        self._refresh_select_options()

    def get_presets(self) -> list[Preset]:
        """Return the current list of presets."""
        return list(self._presets)

    def _get_preset_by_name(self, name: str) -> Preset | None:
        for preset in self._presets:
            if preset.name == name:
                return preset
        return None

    def _refresh_select_options(self, selected_name: str | None = None) -> None:
        select = self.preset_select
        options: list[tuple[str, str]] = [
            (preset.name, preset.name) for preset in self._presets
        ]
        select.set_options(options)
        if selected_name is not None:
            select.value = selected_name
            self._current_preset_name = selected_name
            self.delete_button.disabled = False
        elif self._current_preset_name is not None and any(
            p.name == self._current_preset_name for p in self._presets
        ):
            select.value = self._current_preset_name
            self.delete_button.disabled = False
        else:
            select.value = TextualSelect.BLANK
            self._current_preset_name = None
            self.delete_button.disabled = True

    @property
    def preset_select(self) -> PostingSelect[str]:
        return self.query_one("#preset-select", PostingSelect)

    @property
    def save_button(self) -> Button:
        return self.query_one("#save-preset-btn", Button)

    @property
    def delete_button(self) -> Button:
        return self.query_one("#delete-preset-btn", Button)

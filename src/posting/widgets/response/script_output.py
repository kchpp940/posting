"""Tab for displaying the output of a script.
https://github.com/sergeyklay/gohugo-theme-ed/blob/main/exampleSite/hugo.toml
This could be test results, logs, or other output from pre-request or
post-response scripts.
"""

from typing import Literal
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.css.query import NoMatches
from textual.reactive import Reactive, reactive
from textual.widgets import Label, RichLog

from posting.help_data import HelpData
from posting.widgets.response.response_area import ResponseArea
from posting.widgets.response.response_state import ResponseState, ScriptStatus
from posting.widgets.rich_log import PostingRichLog


class ScriptOutput(VerticalScroll):
    help = HelpData(
        title="Script Output",
        description="""\
This log displays the output of scripts that executed during the last request.
""",
    )

    BINDING_GROUP_TITLE = "Script Output"

    def compose(self) -> ComposeResult:
        self.can_focus = False
        with Horizontal(id="status-bar"):
            with Vertical():
                yield Label("Setup")
                yield Label("-", id="setup-status")
            with Vertical():
                yield Label("Pre-request")
                yield Label("-", id="request-status")
            with Vertical():
                yield Label("Post-response")
                yield Label("-", id="response-status")

        yield Label("Script output", id="script-output-title")
        yield PostingRichLog(markup=True, highlight=True)

    def on_mount(self) -> None:
        try:
            response_area = self.query_ancestor(ResponseArea)
            response_area.watch(
                response_area, "response_state", self._on_response_state_changed
            )
            self._on_response_state_changed(response_area.response_state)
        except NoMatches:
            pass

    def _on_response_state_changed(self, state: ResponseState) -> None:
        self._update_status_labels(state)
        self._update_logs(state)

    def _update_status_labels(self, state: ResponseState) -> None:
        self._set_label_status("setup-status", state.script_setup_status)
        self._set_label_status("request-status", state.script_request_status)
        self._set_label_status("response-status", state.script_response_status)

    def _set_label_status(self, label_id: str, status: ScriptStatus) -> None:
        try:
            label = self.query_one(f"#{label_id}", Label)
        except NoMatches:
            return

        success = status == "success"
        error = status == "error"
        no_script = status == "no-script"

        label.set_class(success, "-success")
        label.set_class(error, "-error")
        label.set_class(no_script, "-no-script")

        if success:
            label.update("Success ✔︎")
        elif error:
            label.update("Error ⨯")
        elif no_script:
            label.update("-")

    def _update_logs(self, state: ResponseState) -> None:
        try:
            rich_log = self.query_one(RichLog)
        except NoMatches:
            return

        current_log_lines = list(rich_log.lines)
        current_count = len(current_log_lines)

        if current_count > len(state.script_logs):
            rich_log.clear()
            for line in state.script_logs:
                rich_log.write(line)
        else:
            new_lines = state.script_logs[current_count:]
            for line in new_lines:
                rich_log.write(line)

    @property
    def rich_log(self) -> RichLog:
        """Get the RichLog widget which stdout and stderr are printed to."""
        return self.query_one(RichLog)

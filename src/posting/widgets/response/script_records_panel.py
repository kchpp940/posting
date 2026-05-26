from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from rich.text import Text
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.reactive import Reactive, reactive
from textual.widget import Widget
from textual.widgets import Collapsible, Label, RichLog, Static

from posting.script_records import (
    RequestExecutionRecord,
    ScriptExecutionRecord,
    ScriptRecordManager,
    ScriptType,
)
from posting.widgets.rich_log import PostingRichLog

if TYPE_CHECKING:
    from posting.app import Posting


class ScriptRecordDetail(Vertical):
    DEFAULT_CSS = """
    ScriptRecordDetail {
        padding: 0 1;
        & Label {
            width: auto;
            &.-success {
                color: $text-success;
            }
            &.-error {
                color: $text-error;
            }
            &.-no-script {
                color: $text-muted;
            }
        }
        & .script-header {
            height: 1;
            margin-bottom: 1;
        }
        & .script-meta {
            color: $text-muted;
            margin-bottom: 1;
        }
        & PostingRichLog {
            height: auto;
            max-height: 15;
            border: solid $primary;
            border-title-color: $text-muted;
        }
    }
    """

    def __init__(
        self,
        record: ScriptExecutionRecord,
        *children: Widget,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
        disabled: bool = False,
    ) -> None:
        super().__init__(
            *children, name=name, id=id, classes=classes, disabled=disabled
        )
        self.record = record

    def compose(self) -> ComposeResult:
        record = self.record
        status_class = "-success" if record.success else "-error" if record.exception else "-no-script"
        status_text = record.status_text

        with Horizontal(classes="script-header"):
            yield Label(f"{record.script_path}:{record.function_name}", classes="script-name")
            yield Label(f" {status_text}", classes=f"script-status {status_class}")
            yield Label(f" {record.duration_ms:.2f}ms", classes="script-duration")

        yield Label(
            f"[dim]Executed at {record.timestamp.strftime('%H:%M:%S.%f')[:-3]}[/]",
            classes="script-meta",
        )

        if record.stdout or record.stderr or record.exception:
            rich_log = PostingRichLog(markup=True, highlight=True, auto_scroll=False)
            yield rich_log

    def on_mount(self) -> None:
        record = self.record
        try:
            rich_log = self.query_one(PostingRichLog)
            if record.stdout:
                for line in record.stdout.splitlines():
                    rich_log.write(f" [green]out[/green] {line}")
            if record.stderr:
                for line in record.stderr.splitlines():
                    rich_log.write(f" [red]err[/red] {line}")
            if record.exception:
                rich_log.write(f" [red]exception[/red] {record.exception}")
        except Exception:
            pass


class RequestExecutionCard(Collapsible):
    DEFAULT_CSS = """
    RequestExecutionCard {
        margin-bottom: 1;
        & > CollapsibleTitle {
            padding: 0 1;
        }
        & .request-execution-header {
            width: 100%;
        }
        & .request-name {
            text-style: bold;
        }
        & .request-time {
            color: $text-muted;
        }
        & .request-duration {
            color: $text-muted;
            margin-left: 1;
        }
        & .status-indicator {
            margin-left: 1;
            &.-has-output {
                color: $text-success;
            }
            &.-no-output {
                color: $text-muted;
            }
        }
    }
    """

    def __init__(
        self,
        record: RequestExecutionRecord,
        *children: Widget,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
        disabled: bool = False,
    ) -> None:
        super().__init__(
            *children, name=name, id=id, classes=classes, disabled=disabled
        )
        self.record = record
        self._update_title()

    def _update_title(self) -> None:
        record = self.record
        time_str = record.timestamp.strftime("%H:%M:%S")
        duration_str = f"{record.total_duration_ms:.2f}ms" if record.total_duration_ms > 0 else "0ms"
        has_output = record.has_any_output

        title = Text()
        title.append(record.request_name or "Unnamed Request", style="bold")
        title.append(f"  {time_str}", style="dim")
        title.append(f"  {duration_str}", style="dim")
        if has_output:
            title.append("  ●", style="green")
        else:
            title.append("  ○", style="dim")

        self.title = title

    def compose(self) -> ComposeResult:
        record = self.record
        for script_type in ["setup", "pre-request", "post-response"]:
            script_record = record.get_record(script_type)  # type: ignore[arg-type]
            if script_record is not None:
                yield ScriptRecordDetail(script_record)


class ScriptRecordsPanel(VerticalScroll):
    help = """
This panel displays the history of script executions for the current request.
Each request execution is archived separately, so switching requests or
resending won't mix old and new records.
"""

    DEFAULT_CSS = """
    ScriptRecordsPanel {
        padding: 0 2;
        & #records-header {
            height: 2;
            margin-bottom: 1;
            border-bottom: solid $primary;
        }
        & #records-title {
            text-style: bold;
        }
        & #no-records {
            color: $text-muted;
            text-align: center;
            padding: 2;
        }
    }
    """

    manager: Reactive[ScriptRecordManager | None] = reactive(None)
    current_request_key: Reactive[str | None] = reactive(None)

    def __init__(
        self,
        *children: Widget,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
        disabled: bool = False,
    ) -> None:
        super().__init__(
            *children, name=name, id=id, classes=classes, disabled=disabled
        )

    def compose(self) -> ComposeResult:
        self.can_focus = False
        with Horizontal(id="records-header"):
            yield Label("Script Execution History", id="records-title")
        yield Static(id="no-records")

    def watch_manager(self, manager: ScriptRecordManager | None) -> None:
        self.refresh_records()

    def watch_current_request_key(self, request_key: str | None) -> None:
        self.refresh_records()

    def refresh_records(self) -> None:
        for child in self.query(RequestExecutionCard):
            child.remove()

        no_records = self.query_one("#no-records", Static)

        if self.manager is None or self.current_request_key is None:
            no_records.update("No request selected.")
            return

        records = self.manager.get_records(self.current_request_key)
        if not records:
            no_records.update("No script execution records yet.\nSend a request to see results here.")
            return

        no_records.update("")

        for i, record in enumerate(records):
            card = RequestExecutionCard(
                record,
                id=f"record-{i}",
                collapsed=i > 0,
            )
            self.mount(card)

    def highlight_latest(self) -> None:
        cards = self.query(RequestExecutionCard)
        if cards:
            first_card = cards[0]
            first_card.collapsed = False
            first_card.scroll_visible()

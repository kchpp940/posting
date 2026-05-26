from typing import Any
from textual.app import ComposeResult
from textual.containers import VerticalScroll
from textual.css.query import NoMatches
from textual.widgets import Label

from posting.widgets.response.response_area import ResponseArea
from posting.widgets.response.response_state import ResponseState


class ResponseTrace(VerticalScroll):
    DEFAULT_CSS = """\
        ResponseTrace {
            padding: 0 2;
        }    
    """

    def __init__(
        self,
        *args: Any,
        **kwargs: Any,
    ) -> None:
        super().__init__(*args, **kwargs)
        self._current_events: dict[str, dict[str, float]] = {}

    def compose(self) -> ComposeResult:
        self.can_focus = False
        events = self._current_events
        if len(events) == 0:
            yield Label("Send a request to view the trace.")
        else:
            for event_name, status_times in events.items():
                if "completed" in status_times:
                    duration_ns = status_times["completed"] - status_times["started"]
                    duration_ms = duration_ns / 1000000
                    yield Label(
                        f"[b]{event_name}[/b]: [green]{duration_ms:.2f}ms[/green]"
                    )
                elif "failed" in status_times:
                    yield Label(f"[b]{event_name}[/b]: [red]failed[/red]")
                else:
                    yield Label(f"[b]{event_name}[/b]: [yellow]waiting[/yellow]")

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
        self._current_events = state.trace_events
        self.app.call_next(self.recompose)

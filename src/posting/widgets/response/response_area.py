import json
import time
import uuid
from typing import Any, Literal

import httpx
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.lazy import Lazy
from textual.reactive import Reactive, reactive
from textual.widgets import TabPane
from textual.widgets._tabbed_content import ContentTabs

from posting.collection import ExampleResponse
from posting.config import SETTINGS
from posting.widgets.response.cookies_table import CookiesSection
from posting.widgets.response.response_body import ResponseTextArea
from posting.widgets.response.response_headers import ResponseHeadersTable
from posting.widgets.response.response_state import ResponseState, ScriptStatus
from posting.widgets.response.response_trace import ResponseTrace
from posting.widgets.response.script_output import ScriptOutput
from posting.widgets.tabbed_content import PostingTabbedContent
from posting.widgets.text_area import TextAreaFooter, TextEditor


class ResponseTabbedContent(PostingTabbedContent):
    pass


class ResponseArea(Vertical):
    COMPONENT_CLASSES = {
        "border-title-status",
    }

    response_state: Reactive[ResponseState] = reactive(ResponseState)

    def __init__(
        self,
        *args: Any,
        **kwargs: Any,
    ) -> None:
        super().__init__(*args, **kwargs)
        self.response_state = ResponseState()
        self._examples: dict[str, ExampleResponse] = {}
        self._example_name_to_id: dict[str, str] = {}

    def on_mount(self) -> None:
        self.border_title = "Response"
        self.add_class("section")
        self.app.theme_changed_signal.subscribe(self, self._update_border_title)

    def compose(self) -> ComposeResult:
        with ResponseTabbedContent(disabled=self.response_state.response is None):
            with TabPane("Body", id="response-body-pane"):
                text_area = ResponseTextArea(language="json")
                yield TextEditor(
                    text_area,
                    TextAreaFooter(text_area),
                )
            with TabPane("Headers", id="response-headers-pane"):
                yield Lazy(ResponseHeadersTable())
            with TabPane("Cookies", id="response-cookies-pane"):
                yield Lazy(CookiesSection())
            with TabPane("Scripts", id="response-scripts-pane"):
                yield Lazy(ScriptOutput())
            with TabPane("Trace", id="response-trace-pane"):
                yield Lazy(ResponseTrace())

    def watch_response_state(self, state: ResponseState) -> None:
        self._update_ui(state)

    def _update_ui(self, state: ResponseState) -> None:
        tabbed_content = self.query_one(ResponseTabbedContent)
        tabbed_content.disabled = (
            state.response is None
            and state.error is None
            and not state.is_viewing_example
        )

        if state.response is not None or state.is_viewing_example:
            self.add_class("response-ready")
        else:
            self.remove_class("response-ready")

        self._update_body(state)
        self._update_headers(state)
        self._update_cookies(state)
        self._update_status_classes(state)
        self._update_border_title(state)
        self._update_border_subtitle(state)

    def _update_body(self, state: ResponseState) -> None:
        text_editor = self.text_editor
        if state.body_language:
            text_editor.language = state.body_language
        text_editor.text_area.text = state.body

    def _update_headers(self, state: ResponseState) -> None:
        headers_table = self.headers_table
        headers_table.clear()
        if state.headers:
            headers_table.add_rows(state.headers)

    def _update_cookies(self, state: ResponseState) -> None:
        cookies_section = self.cookies_section
        cookies_section.table.clear()
        if state.cookies:
            cookies_section.table.add_rows(state.cookies)

    def _update_status_classes(self, state: ResponseState) -> None:
        self.remove_class("success", "warning", "error")
        status_class = self._get_status_class(state)
        if status_class:
            self.add_class(status_class)

    def _get_status_class(self, state: ResponseState) -> str:
        if state.error:
            return "error"
        if state.is_success:
            return "success"
        if state.is_redirect:
            return "warning"
        if state.is_error:
            return "error"
        return ""

    def _update_border_title(self, *_: Any) -> None:
        state = self.response_state
        if state.error:
            self.border_title = "Response [red] Error [/]"
        elif state.status_code is not None:
            style = self.get_component_rich_style("border-title-status")
            example_suffix = ""
            if state.is_viewing_example:
                example = self._examples.get(state.selected_example_id)
                if example:
                    example_suffix = f" [dim](example: {example.name})[/]"
            self.border_title = f"Response [{style}] {state.status_code} {state.reason_phrase or ''} [/]{example_suffix}"
        else:
            self.border_title = "Response"

    def _update_border_subtitle(self, state: ResponseState) -> None:
        settings = SETTINGS.get()
        if (
            settings.response.show_size_and_time
            and state.content_size is not None
            and state.elapsed_ms is not None
        ):
            self.border_subtitle = (
                f"{human_readable_size(state.content_size)} in {state.elapsed_ms:.2f}[dim]ms[/]"
            )
        else:
            self.border_subtitle = ""

    def set_examples(self, examples: list[ExampleResponse]) -> None:
        """Set the available examples from the request model."""
        self._examples = {example.id: example for example in examples}
        self._example_name_to_id = {example.name: example.id for example in examples}

    def add_example(self, example: ExampleResponse) -> None:
        """Add an example to the available examples."""
        self._examples[example.id] = example
        self._example_name_to_id[example.name] = example.id

    def remove_example(self, example_id: str) -> None:
        """Remove an example from the available examples."""
        example = self._examples.pop(example_id, None)
        if example:
            self._example_name_to_id.pop(example.name, None)

        current_state = self.response_state
        if current_state.selected_example_id == example_id:
            if current_state.response is not None:
                self.show_latest()
            else:
                self.response_state = ResponseState(
                    **{
                        **current_state.__dict__,
                        "selected_example_id": None,
                        "is_viewing_example": False,
                    }
                )

    def set_response(self, response: httpx.Response) -> None:
        content_type = response.headers.get("content-type")
        language = content_type_to_language(content_type) if content_type else None

        response_text = response.text
        response_settings = SETTINGS.get().response
        if language == "json" and response_settings.prettify_json:
            try:
                response_text = json.dumps(
                    json.loads(response_text), indent=2, ensure_ascii=False
                )
            except json.JSONDecodeError:
                pass

        current_state = self.response_state
        self.response_state = ResponseState(
            response=response,
            body=response_text,
            body_language=language,
            headers=[(name, value) for name, value in response.headers.items()],
            cookies=[(name, value) for name, value in response.cookies.items()],
            trace_events=current_state.trace_events,
            script_setup_status=current_state.script_setup_status,
            script_request_status=current_state.script_request_status,
            script_response_status=current_state.script_response_status,
            script_logs=current_state.script_logs,
            error=None,
            status_code=response.status_code,
            reason_phrase=response.reason_phrase,
            elapsed_ms=response.elapsed.total_seconds() * 1000,
            content_size=len(response.content),
            selected_example_id=None,
            is_viewing_example=False,
        )

    def set_error(self, error: str) -> None:
        current_state = self.response_state
        self.response_state = ResponseState(
            response=None,
            body="",
            body_language=None,
            headers=[],
            cookies=[],
            trace_events=current_state.trace_events,
            script_setup_status=current_state.script_setup_status,
            script_request_status=current_state.script_request_status,
            script_response_status=current_state.script_response_status,
            script_logs=current_state.script_logs,
            error=error,
            status_code=None,
            reason_phrase=None,
            elapsed_ms=None,
            content_size=None,
            selected_example_id=None,
            is_viewing_example=False,
        )

    def clear(self) -> None:
        current_state = self.response_state
        self.response_state = ResponseState()

    def log_trace_event(self, event_name: str, info: dict[str, Any]) -> None:
        event_name_parts = event_name.rsplit(".", maxsplit=1)
        if len(event_name_parts) != 2:
            return

        base_name, status = event_name_parts
        current_state = self.response_state
        new_events = dict(current_state.trace_events)

        if status == "started":
            new_events[base_name] = {"started": time.perf_counter_ns()}
        elif status == "complete":
            if base_name in new_events:
                new_events[base_name]["completed"] = time.perf_counter_ns()
        elif status == "failed":
            if base_name in new_events:
                new_events[base_name]["failed"] = time.perf_counter_ns()

        self.response_state = ResponseState(
            **{**current_state.__dict__, "trace_events": new_events}
        )

    def clear_trace(self) -> None:
        current_state = self.response_state
        self.response_state = ResponseState(
            **{**current_state.__dict__, "trace_events": {}}
        )

    def set_script_status(
        self, phase: Literal["setup", "request", "response"], status: ScriptStatus
    ) -> None:
        current_state = self.response_state
        updates = {"script_logs": current_state.script_logs}
        if phase == "setup":
            updates["script_setup_status"] = status
        elif phase == "request":
            updates["script_request_status"] = status
        elif phase == "response":
            updates["script_response_status"] = status

        self.response_state = ResponseState(
            **{**current_state.__dict__, **updates}
        )

    def log_script_output(self, message: str) -> None:
        current_state = self.response_state
        new_logs = current_state.script_logs + [message]
        self.response_state = ResponseState(
            **{**current_state.__dict__, "script_logs": new_logs}
        )

    def reset_scripts(self) -> None:
        current_state = self.response_state
        self.response_state = ResponseState(
            **{
                **current_state.__dict__,
                "script_setup_status": "no-script",
                "script_request_status": "no-script",
                "script_response_status": "no-script",
                "script_logs": [],
            }
        )

    def create_example(self, name: str) -> ExampleResponse:
        """Create an ExampleResponse from the current response state."""
        current_state = self.response_state

        if current_state.status_code is None:
            raise ValueError("Cannot save example: no response to save")

        content_type = None
        for header_name, header_value in current_state.headers:
            if header_name.lower() == "content-type":
                content_type = header_value
                break

        example = ExampleResponse(
            id=str(uuid.uuid4()),
            name=name,
            status_code=current_state.status_code,
            reason_phrase=current_state.reason_phrase or "",
            headers=current_state.headers,
            body=current_state.body,
            content_type=content_type,
            cookies=current_state.cookies,
            elapsed_ms=current_state.elapsed_ms,
            content_size=current_state.content_size,
        )

        return example

    def select_example(self, example_id: str) -> None:
        if example_id not in self._examples:
            return

        example = self._examples[example_id]
        current_state = self.response_state

        content_type = example.content_type
        language = content_type_to_language(content_type) if content_type else None

        response_settings = SETTINGS.get().response
        body = example.body
        if language == "json" and response_settings.prettify_json:
            try:
                body = json.dumps(
                    json.loads(body), indent=2, ensure_ascii=False
                )
            except json.JSONDecodeError:
                pass

        self.response_state = ResponseState(
            response=current_state.response,
            body=body,
            body_language=language,
            headers=example.headers,
            cookies=example.cookies,
            trace_events=current_state.trace_events,
            script_setup_status=current_state.script_setup_status,
            script_request_status=current_state.script_request_status,
            script_response_status=current_state.script_response_status,
            script_logs=current_state.script_logs,
            error=None,
            status_code=example.status_code,
            reason_phrase=example.reason_phrase,
            elapsed_ms=example.elapsed_ms,
            content_size=example.content_size,
            selected_example_id=example_id,
            is_viewing_example=True,
        )

    def select_example_by_name(self, name: str) -> None:
        example_id = self._example_name_to_id.get(name)
        if example_id:
            self.select_example(example_id)

    def show_latest(self) -> None:
        current_state = self.response_state

        if not current_state.is_viewing_example or current_state.response is None:
            return

        self.response_state = ResponseState(
            response=current_state.response,
            body=_format_response_body(
                current_state.response.text,
                current_state.response.headers.get("content-type"),
            ),
            body_language=content_type_to_language(
                current_state.response.headers.get("content-type")
            ),
            headers=[(name, value) for name, value in current_state.response.headers.items()],
            cookies=[(name, value) for name, value in current_state.response.cookies.items()],
            trace_events=current_state.trace_events,
            script_setup_status=current_state.script_setup_status,
            script_request_status=current_state.script_request_status,
            script_response_status=current_state.script_response_status,
            script_logs=current_state.script_logs,
            error=None,
            status_code=current_state.response.status_code,
            reason_phrase=current_state.response.reason_phrase,
            elapsed_ms=current_state.response.elapsed.total_seconds() * 1000,
            content_size=len(current_state.response.content),
            selected_example_id=None,
            is_viewing_example=False,
        )

    def get_examples(self) -> dict[str, ExampleResponse]:
        return self._examples

    def get_example(self, example_id: str) -> ExampleResponse | None:
        return self._examples.get(example_id)

    def get_example_by_name(self, name: str) -> ExampleResponse | None:
        example_id = self._example_name_to_id.get(name)
        return self._examples.get(example_id) if example_id else None

    def has_examples(self) -> bool:
        return len(self._examples) > 0

    @property
    def text_editor(self) -> TextEditor:
        return self.query_one(TextEditor)

    @property
    def headers_table(self) -> ResponseHeadersTable:
        return self.query_one(ResponseHeadersTable)

    @property
    def cookies_section(self) -> CookiesSection:
        return self.query_one(CookiesSection)

    @property
    def tabbed_content(self) -> ResponseTabbedContent:
        return self.query_one(ResponseTabbedContent)

    @property
    def content_tabs(self) -> ContentTabs:
        return self.tabbed_content.query_one(ContentTabs)

    @property
    def response(self) -> httpx.Response | None:
        return self.response_state.response

    @response.setter
    def response(self, value: httpx.Response | None) -> None:
        if value is None:
            self.clear()
        else:
            self.set_response(value)


def _format_response_body(text: str, content_type: str | None) -> str:
    language = content_type_to_language(content_type) if content_type else None
    response_settings = SETTINGS.get().response
    if language == "json" and response_settings.prettify_json:
        try:
            return json.dumps(
                json.loads(text), indent=2, ensure_ascii=False
            )
        except json.JSONDecodeError:
            pass
    return text


def content_type_to_language(content_type: str) -> str | None:
    if content_type.startswith("application/json"):
        return "json"
    elif content_type.startswith("text/html") or content_type.startswith(
        "application/xml"
    ):
        return "html"
    elif content_type.startswith("text/css"):
        return "css"
    elif content_type.startswith("text/plain"):
        return None
    return "json"


def human_readable_size(size: float, decimal_places: int = 2) -> str:
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if size < 1024:
            return f"{size:.{decimal_places}f}[dim]{unit}[/]"
        size /= 1024

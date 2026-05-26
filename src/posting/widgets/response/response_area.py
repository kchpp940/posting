import json
import httpx
from textual.lazy import Lazy
from textual import on
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.reactive import Reactive, reactive
from textual.widgets import TabPane
from textual.widgets._tabbed_content import ContentTabs

from posting.collection import ResponseExample
from posting.config import SETTINGS
from posting.widgets.response.cookies_table import CookiesSection
from posting.widgets.response.response_body import ResponseTextArea
from posting.widgets.response.response_examples import ResponseExamples
from posting.widgets.response.response_headers import ResponseHeadersTable
from posting.widgets.response.response_trace import ResponseTrace
from posting.widgets.response.script_output import ScriptOutput
from posting.widgets.tabbed_content import PostingTabbedContent
from posting.widgets.text_area import TextAreaFooter, TextEditor


class ResponseTabbedContent(PostingTabbedContent):
    pass


class ResponseArea(Vertical):
    """
    The response area.

    Owns the complete state of what is currently being displayed:
      * The latest live HTTP response (`_latest_response`)
      * The list of saved examples (`response_examples`)
      * Which view is active: latest vs saved example (`viewed_example`)

    The Examples table in the UI is always kept in sync with the current
    view via `set_viewing_latest()` / `set_viewing_example()`.
    """

    COMPONENT_CLASSES = {
        "border-title-status",
    }

    response: Reactive[httpx.Response | None] = reactive(None)
    response_examples: Reactive[list[ResponseExample]] = reactive(
        list, init=False, always_update=True
    )
    viewed_example: Reactive[ResponseExample | None] = reactive(
        None, init=False, always_update=True
    )

    def on_mount(self) -> None:
        self.border_title = "Response"
        self.border_subtitle = ""
        # The actual latest response from the server. NEVER overwritten.
        self._latest_response: httpx.Response | None = None
        self.add_class("section")
        self.app.theme_changed_signal.subscribe(self, self.on_theme_change)

    def compose(self) -> ComposeResult:
        with ResponseTabbedContent(disabled=self.response is None):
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
            with TabPane("Examples", id="response-examples-pane"):
                yield ResponseExamples()

    def on_theme_change(self, _) -> None:
        """Re-render the border title after a theme change."""
        if self.viewed_example is not None:
            self.border_title = self._make_example_border_title(
                self.viewed_example
            )
        elif self._latest_response:
            self.border_title = self._make_border_title(self._latest_response)

    def watch_response(self, response: httpx.Response | None) -> None:
        """Store the new latest response and, if viewing latest, render it.

        When the user is viewing a saved example, receiving a new response
        does NOT change what they are looking at — the new response is
        simply stored for later, and they can switch to it via the
        Examples table or the "Show latest" action.
        """
        self._latest_response = response
        if response is None:
            return
        self.query_one(ResponseTabbedContent).disabled = False

        # Only auto-switch to the new response if we're not viewing an example.
        if self.viewed_example is None:
            self._render_latest_response()

    def watch_viewed_example(
        self, example: ResponseExample | None
    ) -> None:
        """Switch the active view between latest and a saved example.

        This is the single source of truth for the current view. Both the
        rendered content (Body / Headers / etc.) and the Examples table
        highlighting are updated to match.
        """
        if example is not None:
            self._render_example(example)
            self.examples_widget.set_viewing_example(example)
        elif self._latest_response is not None:
            self._render_latest_response()
            self.examples_widget.set_viewing_latest()
        else:
            self.examples_widget.set_viewing_latest()

    def watch_response_examples(
        self, examples: list[ResponseExample]
    ) -> None:
        """Update the Examples table when the list of saved examples changes.

        If the user was viewing a saved example that still exists in the
        new list, they keep viewing it. If it was deleted, they are
        automatically switched back to viewing the latest response.
        """
        widget = self.examples_widget

        previous_example = self.viewed_example
        widget.refresh_examples(examples)

        if previous_example is not None:
            still_exists = any(
                self._is_same_example(previous_example, ex) for ex in examples
            )
            if not still_exists:
                # The example we were viewing was deleted — fall back to latest.
                self.viewed_example = None
            else:
                # Re-find the (possibly updated) example in the new list.
                updated = next(
                    (
                        ex
                        for ex in examples
                        if self._is_same_example(previous_example, ex)
                    ),
                    None,
                )
                if updated is not None and updated is not previous_example:
                    self.viewed_example = updated

    # --- Rendering ----------------------------------------------------------

    def _render_latest_response(self) -> None:
        """Render the stored latest HTTP response in the response area.

        This only changes what is displayed; it does not modify
        `_latest_response` or the examples list.
        """
        response = self._latest_response
        if response is None:
            return

        self.add_class("response-ready")

        content_type = response.headers.get("content-type")
        if content_type:
            language = content_type_to_language(content_type)
            self.text_editor.language = language

        response_text_area = self.text_editor.text_area
        response_text = response.text
        response_settings = SETTINGS.get().response
        if response_text_area.language == "json" and response_settings.prettify_json:
            try:
                response_text = json.dumps(
                    json.loads(response_text), indent=2, ensure_ascii=False
                )
            except json.JSONDecodeError:
                pass

        response_text_area.text = response_text

        response_headers_table = self.headers_table
        response_headers_table.clear()
        response_headers_table.add_rows(
            [(name, value) for name, value in response.headers.items()]
        )

        cookies_section = self.cookies_section
        cookies_section.table.clear()
        cookies_section.table.add_rows(
            [(name, value) for name, value in response.cookies.items()]
        )

        self.remove_class("success", "warning", "error", "example")
        if response.status_code < 300:
            self.add_class("success")
        elif response.status_code < 400:
            self.add_class("warning")
        else:
            self.add_class("error")

        self.border_title = self._make_border_title(response)

        settings = SETTINGS.get()
        if settings.response.show_size_and_time:
            self.border_subtitle = f"{human_readable_size(len(response.content))} in {response.elapsed.total_seconds() * 1000:.2f}[dim]ms[/]"
        else:
            self.border_subtitle = ""

    def _render_example(self, example: ResponseExample) -> None:
        """Render a saved response example in the response area.

        This only changes what is displayed; it does not modify
        `_latest_response` or the examples list.
        """
        self.add_class("response-ready")

        body_text = example.body or ""
        content_type = next(
            (
                header.value
                for header in example.headers
                if header.name.lower() == "content-type"
            ),
            None,
        )
        if content_type:
            language = content_type_to_language(content_type)
            self.text_editor.language = language
            if language == "json" and SETTINGS.get().response.prettify_json:
                try:
                    body_text = json.dumps(
                        json.loads(body_text), indent=2, ensure_ascii=False
                    )
                except json.JSONDecodeError:
                    pass
        else:
            self.text_editor.language = "json"

        self.text_editor.text_area.text = body_text

        response_headers_table = self.headers_table
        response_headers_table.clear()
        response_headers_table.add_rows(
            [(header.name, header.value) for header in example.headers]
        )

        self.cookies_section.table.clear()

        self.remove_class("success", "warning", "error", "example")
        self.add_class("example")
        if example.status_code < 300:
            self.add_class("success")
        elif example.status_code < 400:
            self.add_class("warning")
        else:
            self.add_class("error")

        self.border_title = self._make_example_border_title(example)
        label = example.name or "saved example"
        self.border_subtitle = f"[dim]example:[/] {label}"

    # --- Helpers ------------------------------------------------------------

    @staticmethod
    def _is_same_example(a: ResponseExample, b: ResponseExample) -> bool:
        """Check whether two ResponseExample instances refer to the same
        saved example using the (name, created_at, status_code) triple.
        """
        return (
            a.name == b.name
            and a.created_at == b.created_at
            and a.status_code == b.status_code
        )

    def _make_border_title(self, response: httpx.Response) -> str:
        style = self.get_component_rich_style("border-title-status")
        return f"Response [{style}] {response.status_code} {response.reason_phrase} [/]"

    def _make_example_border_title(self, example: ResponseExample) -> str:
        style = self.get_component_rich_style("border-title-status")
        return f"Example [{style}] {example.status_code} {example.reason_phrase} [/]"

    # --- Widget accessors ---------------------------------------------------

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
    def examples_widget(self) -> ResponseExamples:
        return self.query_one(ResponseExamples)

    # --- Event handlers from Examples widget --------------------------------

    @on(ResponseExamples.ExampleSelected)
    def _on_example_selected(
        self, event: ResponseExamples.ExampleSelected
    ) -> None:
        self.viewed_example = event.example

    @on(ResponseExamples.ShowLatestRequested)
    def _on_show_latest(self, event: ResponseExamples.ShowLatestRequested) -> None:
        self.viewed_example = None


def content_type_to_language(content_type: str) -> str | None:
    """Given the value of an HTTP content-type header, return the name
    of the language to use in the response body text area."""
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


def human_readable_size(size: float, decimal_places: int = 2) -> str:  # type: ignore
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if size < 1024:
            return f"{size:.{decimal_places}f}[dim]{unit}[/]"
        size /= 1024

from dataclasses import dataclass, field
from typing import Literal

import httpx

ScriptStatus = Literal["success", "error", "no-script"]


@dataclass
class ResponseState:
    response: httpx.Response | None = None
    body: str = ""
    body_language: str | None = None
    headers: list[tuple[str, str]] = field(default_factory=list)
    cookies: list[tuple[str, str]] = field(default_factory=list)
    trace_events: dict[str, dict[str, float]] = field(default_factory=dict)
    script_setup_status: ScriptStatus = "no-script"
    script_request_status: ScriptStatus = "no-script"
    script_response_status: ScriptStatus = "no-script"
    script_logs: list[str] = field(default_factory=list)
    error: str | None = None
    status_code: int | None = None
    reason_phrase: str | None = None
    elapsed_ms: float | None = None
    content_size: int | None = None
    selected_example_id: str | None = None
    is_viewing_example: bool = False

    @property
    def is_success(self) -> bool:
        return self.status_code is not None and self.status_code < 300

    @property
    def is_redirect(self) -> bool:
        return (
            self.status_code is not None
            and self.status_code >= 300
            and self.status_code < 400
        )

    @property
    def is_error(self) -> bool:
        return self.error is not None or (
            self.status_code is not None and self.status_code >= 400
        )

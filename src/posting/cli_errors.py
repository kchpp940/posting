from __future__ import annotations

import sys
from functools import wraps
from typing import Any, Callable, TypeVar

from rich.console import Console
from rich.panel import Panel

from posting.errors import (
    AppError,
    ExportError,
    FileError,
    ImportError,
    InternalError,
    NetworkError,
    ParameterError,
    ValidationError,
)
from posting.exit_codes import (
    EXPORT_ERROR,
    FILE_ERROR,
    IMPORT_ERROR,
    INTERNAL_ERROR,
    NETWORK_ERROR,
    PARAMETER_ERROR,
    VALIDATION_ERROR,
)

console = Console()


_EXIT_CODE_MAP: dict[type[AppError], int] = {
    ParameterError: PARAMETER_ERROR,
    FileError: FILE_ERROR,
    NetworkError: NETWORK_ERROR,
    ValidationError: VALIDATION_ERROR,
    InternalError: INTERNAL_ERROR,
    ImportError: IMPORT_ERROR,
    ExportError: EXPORT_ERROR,
}


def get_exit_code(error: AppError) -> int:
    for cls, code in _EXIT_CODE_MAP.items():
        if isinstance(error, cls):
            return code
    return INTERNAL_ERROR


def format_cli_error(error: AppError | Exception) -> None:
    if isinstance(error, AppError):
        title = f"[bold red]{error.error_type}[/bold red]"
        content = f"[red]{error.message}[/red]"

        if error.details:
            content += f"\n\n[dim]{error.details}[/dim]"

        console.print(Panel(content, title=title, border_style="red"))

        if error.show_traceback:
            console.print_exception()
    else:
        console.print(
            Panel(
                f"[red]{str(error)}[/red]",
                title="[bold red]Unexpected Error[/bold red]",
                border_style="red",
            )
        )
        console.print_exception()


F = TypeVar("F", bound=Callable[..., Any])


def handle_cli_errors(func: F) -> F:
    @wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            return func(*args, **kwargs)
        except AppError as e:
            format_cli_error(e)
            sys.exit(get_exit_code(e))
        except SystemExit:
            raise
        except Exception as e:
            internal_error = InternalError(
                message="An unexpected error occurred",
                details=str(e),
            )
            format_cli_error(internal_error)
            sys.exit(get_exit_code(internal_error))

    return wrapper  # type: ignore[return-value]

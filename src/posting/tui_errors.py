from __future__ import annotations

from posting.errors import AppError


def to_notification(error: AppError | Exception) -> tuple[str, str, str]:
    if isinstance(error, AppError):
        return (error.message, error.error_type, error.severity)
    return (str(error), "Error", "error")

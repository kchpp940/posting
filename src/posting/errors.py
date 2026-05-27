from __future__ import annotations


class AppError(Exception):
    error_type: str = "Error"
    severity: str = "error"
    show_traceback: bool = False

    def __init__(self, message: str, details: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details


class ParameterError(AppError):
    error_type = "Parameter Error"
    severity = "warning"


class FileError(AppError):
    error_type = "File Error"


class NetworkError(AppError):
    error_type = "Network Error"
    show_traceback = True


class ValidationError(AppError):
    error_type = "Validation Error"
    severity = "warning"


class InternalError(AppError):
    error_type = "Internal Error"
    show_traceback = True


class ImportError(AppError):
    error_type = "Import Error"


class ExportError(AppError):
    error_type = "Export Error"

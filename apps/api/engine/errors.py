"""Typed domain exceptions mapped deterministically to RFC HTTP envelopes."""

from __future__ import annotations


class ApexError(Exception):
    """Base error with HTTP status code and machine-readable code."""

    status_code: int = 500
    code: str = "internal_error"

    def __init__(self, message: str, *, code: str | None = None, status_code: int | None = None):
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code


class InvalidRequestError(ApexError):
    status_code = 400
    code = "invalid_request"


class UploadValidationError(ApexError):
    status_code = 400
    code = "upload_validation_failed"


class PayloadTooLargeError(ApexError):
    status_code = 413
    code = "payload_too_large"


class UnsupportedFormatError(ApexError):
    status_code = 415
    code = "unsupported_media_type"


class WorkspaceNotFoundError(ApexError):
    status_code = 404
    code = "workspace_not_found"


class IngestionError(ApexError):
    status_code = 422
    code = "ingestion_failed"


class CleaningError(ApexError):
    status_code = 422
    code = "cleaning_failed"


class SecurityViolationError(ApexError):
    status_code = 403
    code = "security_violation"


class QueryTimeoutError(ApexError):
    status_code = 408
    code = "query_timeout"


class QueryExecutionError(ApexError):
    status_code = 422
    code = "query_execution_failed"


class MemoryLimitExceededError(ApexError):
    status_code = 422
    code = "memory_limit_exceeded"


class LLMNotConfiguredError(ApexError):
    status_code = 503
    code = "llm_not_configured"


class LLMProviderError(ApexError):
    status_code = 502
    code = "llm_provider_error"

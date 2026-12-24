"""Consistent API error envelope and domain exceptions.

Every error response has the shape::

    {"detail": "<human message>", "code": "<machine code>", "errors": {<field>: [<msg>, ...]}}

``errors`` is present only for validation problems.
"""

import logging

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import DataError, IntegrityError, OperationalError
from django.http import Http404
from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.views import exception_handler

logger = logging.getLogger(__name__)


class DomainError(exceptions.APIException):
    """A business rule rejected the request (HTTP 409 by default)."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "The request conflicts with the current state of the resource."
    default_code = "conflict"

    def __init__(self, detail: str | None = None, code: str | None = None, field: str | None = None):
        super().__init__(detail=detail, code=code)
        self.field = field


class InvalidTransition(DomainError):
    default_detail = "This status change is not allowed."
    default_code = "invalid_transition"


def _flatten(data):
    if isinstance(data, dict):
        return {k: _flatten(v) for k, v in data.items()}
    if isinstance(data, list):
        return [str(item) if not isinstance(item, (dict, list)) else _flatten(item) for item in data]
    return [str(data)]


def api_exception_handler(exc, context):
    if isinstance(exc, DjangoValidationError):
        exc = exceptions.ValidationError(exc.message_dict if hasattr(exc, "message_dict") else exc.messages)
    elif isinstance(exc, Http404):
        exc = exceptions.NotFound()
    elif isinstance(exc, DjangoPermissionDenied):
        exc = exceptions.PermissionDenied()
    elif isinstance(exc, IntegrityError):
        # Constraint violations that slipped past service-level checks: never leak SQL.
        logger.warning("Integrity error surfaced to API: %s", exc.__class__.__name__)
        return Response(
            {"detail": "The request conflicts with existing data.", "code": "conflict"},
            status=status.HTTP_409_CONFLICT,
        )

    if isinstance(exc, DataError):
        # A value the column cannot hold (too long, out of range) is the caller's mistake, not a crash.
        logger.warning("Value rejected by the database: %s", exc.__class__.__name__)
        return Response(
            {"detail": "A value is too long or out of range.", "code": "invalid"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if isinstance(exc, OperationalError):
        from .db import DEADLOCK_DETECTED, SERIALIZATION_FAILURE, sqlstate

        if sqlstate(exc) in (DEADLOCK_DETECTED, SERIALIZATION_FAILURE):
            # Defence in depth: services lock rows to avoid this, but a lost race
            # must surface as a retryable conflict, never a 500.
            logger.warning("Transaction conflict surfaced to API: %s", sqlstate(exc))
            return Response(
                {"detail": "Another change happened at the same time. Please try again.", "code": "retry"},
                status=status.HTTP_409_CONFLICT,
            )
        return None

    response = exception_handler(exc, context)
    if response is None:
        return None

    if isinstance(exc, exceptions.ValidationError):
        errors = _flatten(exc.detail)
        if isinstance(errors, list):
            errors = {"non_field_errors": errors}
        first = next(iter(errors.values()), ["Invalid input."])
        detail = first[0] if isinstance(first, list) and first and isinstance(first[0], str) else "Invalid input."
        response.data = {"detail": detail, "code": "invalid", "errors": errors}
    else:
        codes = exc.get_codes() if hasattr(exc, "get_codes") else "error"
        detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
        payload = {"detail": str(detail), "code": codes if isinstance(codes, str) else "error"}
        field = getattr(exc, "field", None)
        if field:
            payload["errors"] = {field: [str(detail)]}
        response.data = payload
    return response

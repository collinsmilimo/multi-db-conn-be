from rest_framework.views import exception_handler
from rest_framework.response import Response
from rest_framework import status


class ConnectorError(Exception):
    """Base exception for all connector failures."""

    def __init__(self, message: str, original: Exception = None):
        super().__init__(message)
        self.original = original

    def __str__(self):
        base = super().__str__()
        if self.original:
            return f"{base} | caused by: {type(self.original).__name__}: {self.original}"
        return base


class ConnectionError(ConnectorError):
    """Raised when the initial connection attempt fails."""


class AuthenticationError(ConnectorError):
    """Raised on bad credentials."""


class QueryError(ConnectorError):
    """Raised when a query execution fails."""


class UnsupportedOperationError(ConnectorError):
    """Raised when a connector doesn't support an operation."""


# ---------------------------------------------------------------------------
# DRF exception handler
# ---------------------------------------------------------------------------

def custom_exception_handler(exc, context):
    response = exception_handler(exc, context)

    if isinstance(exc, ConnectorError):
        return Response(
            {
                'error': type(exc).__name__,
                'detail': str(exc),
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    if response is not None:
        response.data = {
            'error': response.status_text,
            'detail': response.data,
        }

    return response

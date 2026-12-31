"""Decorators for error handling and common patterns."""

import logging
from collections.abc import Callable
from functools import wraps

from fastmcp.exceptions import ToolError

from utils.circuit_breaker import failure_of_exception
from utils.constants import MSG_QUERY_FAILED, MSG_SOURCE_DOWN
from utils.errors import InvalidArgument, UpstreamUnavailable

logger = logging.getLogger(__name__)


def describe_failure(e: Exception) -> str:
    """``e`` for the tool's caller: a site that does not answer (timeout, no connection, HTTP 403 / 429 / 5xx) in words
    that cannot be read as "no data", anything else by its own message."""
    failure = None if isinstance(e, UpstreamUnavailable) else failure_of_exception(e)
    return MSG_SOURCE_DOWN.format(reason=failure.reason) if failure else str(e)


def handle_api_errors[**P, R]() -> Callable[[Callable[P, R]], Callable[P, R]]:
    """
    Decorator that reports a tool's failures as MCP errors with the localized message.

    Any exception becomes ``ToolError(MSG_QUERY_FAILED)``, which FastMCP returns with
    ``isError=true``. Returning the message as an ordinary string would tell the client the
    call succeeded, and leaving the exception to FastMCP would give the client its English
    ``Error calling tool …`` text instead. A ``ToolError`` raised by the tool itself passes
    through as is, and ``utils.errors.InvalidArgument`` (a bad argument noticed in utils/, e.g. by
    ``Page``) becomes a ``ToolError`` with its own message.

    The message tells the states of a source apart, because only one of them means there is nothing to find: it cannot be
    reached (``describe_failure``), says it is under maintenance, or answers with a page nobody can place
    (``utils.errors.page_message``). "查無…" is a reply, never an error.

    This is the one place a failure is logged: with the tool's name, the arguments it was called
    with, and the traceback, which ends with the URL being fetched (a note ``TWSEAPIClient`` adds).

    The tool stays a plain function: FastMCP 4 runs sync tools in a worker thread, so one
    blocked on ``requests`` or on the client's throttle wait does not stall the server.

    Usage:
        @handle_api_errors()
        def get_stock_info(code: StockCode) -> str:
            ...
    """
    def decorator(func: Callable[P, R]) -> Callable[P, R]:
        @wraps(func)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            try:
                return func(*args, **kwargs)
            except ToolError:
                raise
            except InvalidArgument as e:
                # The caller's argument, raised from utils/ (which cannot import ToolError)
                raise ToolError(str(e)) from e
            except Exception as e:
                called_with = ", ".join([*map(repr, args), *(f"{name}={value!r}" for name, value in kwargs.items())])
                logger.error(f"Error in {func.__name__}({called_with}): {e}", exc_info=True)
                raise ToolError(MSG_QUERY_FAILED.format(error=describe_failure(e))) from e

        return wrapper
    return decorator

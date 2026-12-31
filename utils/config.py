"""Configuration management for TWStockMCPServer.

This module centralizes all configuration values and supports environment variable overrides.
"""

import os
from typing import Final


class APIConfig:
    """TWSE API configuration settings."""

    # API Base URL
    BASE_URL: Final[str] = os.getenv(
        'TWSE_API_BASE_URL',
        'https://openapi.twse.com.tw/v1'
    )

    # User Agent for API requests
    USER_AGENT: Final[str] = os.getenv(
        'TWSE_USER_AGENT',
        'stock-mcp/1.0'
    )

    # Minimum interval between API requests (seconds) to avoid rate limiting
    REQUEST_INTERVAL: Final[float] = float(os.getenv(
        'TWSE_REQUEST_INTERVAL',
        '0.5'
    ))

    # Default timeout for API requests (seconds)
    DEFAULT_TIMEOUT: Final[float] = float(os.getenv(
        'TWSE_API_TIMEOUT',
        '30.0'
    ))

    # TLS certificate verification for every upstream (on by default; every host verifies,
    # see utils/http_transport.py). Setting it to false turns verification off everywhere — an
    # escape hatch for e.g. a TLS-intercepting corporate proxy, not something any upstream needs.
    VERIFY_SSL: Final[bool] = os.getenv(
        'TWSE_VERIFY_SSL',
        'true'
    ).lower() in ('true', '1', 'yes')

    # How long (seconds) TWSEAPIClient.fetch_data keeps an OpenAPI list in the response cache.
    # A single prompt often triggers several tools that hit the same endpoint (e.g. multiple
    # company-lookup tools reading the same full company list) within seconds of each other;
    # this avoids re-downloading the whole list for each one. Set to 0 to disable caching.
    CACHE_TTL: Final[float] = float(os.getenv(
        'TWSE_CACHE_TTL',
        '60'
    ))

    # Upper bound on entries in the response cache: the OpenAPI lists (CACHE_TTL) and what fetch_json /
    # fetch_bytes read when a tool passes ``cache_ttl``. Keys include query parameters, so without a bound a
    # long-running server would keep one entry per distinct query forever.
    RESPONSE_CACHE_MAX_ENTRIES: Final[int] = int(os.getenv(
        'TWSE_RESPONSE_CACHE_MAX_ENTRIES',
        '256'
    ))
    # Bodies run from 1 KB to 48 MB (every warrant), so the entry count alone does not bound memory. When a new
    # reply would exceed this many bytes, the oldest ones are dropped first.
    RESPONSE_CACHE_MAX_BYTES: Final[int] = int(os.getenv(
        'TWSE_RESPONSE_CACHE_MAX_BYTES',
        '67108864'
    ))

    # Per-site circuit breaker (utils/circuit_breaker.py): this many failed requests in a row to
    # one site (or one refusal: HTTP 403/429, a block page) stop requests to it for the cooldown,
    # which doubles each time the probe after it fails, up to the maximum. 0 disables the breaker.
    BREAKER_FAILURES: Final[int] = int(os.getenv(
        'TWSE_BREAKER_FAILURES',
        '3'
    ))
    BREAKER_COOLDOWN: Final[float] = float(os.getenv(
        'TWSE_BREAKER_COOLDOWN',
        '30'
    ))
    BREAKER_MAX_COOLDOWN: Final[float] = float(os.getenv(
        'TWSE_BREAKER_MAX_COOLDOWN',
        '600'
    ))


class ServerConfig:
    """How the server runs (server.py) and which tools it shows."""

    # Transport: HTTP on PORT, or stdio (what desktop clients start) when MCP_STDIO is 1 / true.
    PORT: Final[int] = int(os.getenv(
        'PORT',
        '8000'
    ))
    STDIO: Final[bool] = os.getenv(
        'MCP_STDIO',
        'false'
    ).lower() in ('true', '1')

    # Data sources to serve: comma-separated source tags (tools.SOURCES: twse, tpex, taifex, mops,
    # tdcc, sitca, ndc, cbc). INCLUDE empty = every source; EXCLUDE is taken off what INCLUDE leaves.
    # A tool that reads a source not served is hidden (tools.show_only_sources), e.g.
    # TWSE_EXCLUDE_SOURCES=taifex drops the futures/options tools from tools/list.
    INCLUDE_SOURCES: Final[str] = os.getenv(
        'TWSE_INCLUDE_SOURCES',
        ''
    )
    EXCLUDE_SOURCES: Final[str] = os.getenv(
        'TWSE_EXCLUDE_SOURCES',
        ''
    )

    # Last-resort cap on one tool reply, in bytes of the serialized result (FastMCP's
    # ResponseLimitingMiddleware): a longer reply is cut and ends with a notice. Tools keep their own
    # row limits; normal replies measured 2-48 KB and a whole board at once (every listed stock,
    # every TXO strike) 110-280 KB, while every warrant at once is 5.6 MB. 0 turns the cap off.
    MAX_RESPONSE_BYTES: Final[int] = int(os.getenv(
        'TWSE_MAX_RESPONSE_BYTES',
        '500000'
    ))


class DisplayConfig:
    """Display and formatting configuration."""

    # Default number of records to display in list responses
    DEFAULT_DISPLAY_LIMIT: Final[int] = int(os.getenv(
        'DISPLAY_LIMIT',
        '50'
    ))


class TestConfig:
    """Test-specific configuration."""

    # Delay between test requests (seconds)
    TEST_DELAY: Final[float] = float(os.getenv(
        'PYTEST_DELAY_SECONDS',
        '1.0'
    ))


# Convenience exports
__all__ = [
    'APIConfig',
    'ServerConfig',
    'DisplayConfig',
    'TestConfig',
]

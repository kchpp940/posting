"""Response-side adapters.

This module is the single entry point for translating httpx response-side
objects into collection-layer models. It complements ``request_build``
which handles the request-side pipeline.

The separation ensures the send path in ``request_build`` stays focused on
"input ``RequestModel`` → resolved ``RequestModel`` / ``httpx.Request``"
without mixing in response-side concerns.
"""

from __future__ import annotations

import httpx

from posting.collection import Cookie


def cookies_from_httpx(cookies: httpx.Cookies) -> list[Cookie]:
    """Translate an ``httpx.Cookies`` into a list of collection-layer ``Cookie`` models."""
    return [Cookie(name=name, value=value) for name, value in cookies.items()]

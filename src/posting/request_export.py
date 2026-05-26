"""Request export utilities.

This module is the single entry point for translating a ``RequestModel`` into
other formats such as cURL command strings. It depends only on the
collection-layer data models and the standard library; it does not import
anything from the UI widgets or the httpx build pipeline.
"""

from __future__ import annotations

from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from posting.collection import RequestModel


def to_curl(request: RequestModel, extra_args: str = "") -> str:
    """Convert the request model to a cURL command.

    Args:
        request: The request model to export.
        extra_args: Optional string of extra arguments to insert into
            the command after the ``curl`` keyword.

    Returns:
        A string of the cURL command that can be used via the command line.
    """
    parts = ["curl"]
    if extra_args:
        parts.append(extra_args)

    if request.method != "GET":
        parts.append(f"-X {request.method}")

    for header in request.headers:
        if header.enabled:
            parts.append(f"-H '{header.name}: {header.value}'")

    parsed_url = urlparse(request.url)
    existing_params = parse_qsl(parsed_url.query)
    if request.params:
        for param in request.params:
            if param.enabled:
                existing_params.append((param.name, param.value))

    new_query = urlencode(existing_params)
    new_url = urlunparse(
        (
            parsed_url.scheme,
            parsed_url.netloc,
            parsed_url.path,
            parsed_url.params,
            new_query,
            parsed_url.fragment,
        )
    )

    if request.body and request.body.content:
        parts.append(f"-d '{request.body.content}'")

    if request.body and request.body.form_data:
        for item in request.body.form_data:
            if item.enabled:
                parts.append(f"-d '{item.name}={item.value}'")

    if request.auth:
        if request.auth.type == "basic" and request.auth.basic:
            parts.append(
                f"-u '{request.auth.basic.username}:{request.auth.basic.password}'"
            )
        elif request.auth.type == "digest" and request.auth.digest:
            parts.append(
                f"--digest -u '{request.auth.digest.username}:{request.auth.digest.password}'"
            )

    for cookie in request.cookies:
        if cookie.enabled:
            parts.append(f"--cookie '{cookie.name}={cookie.value}'")

    if not request.options.follow_redirects:
        parts.append("--no-location")

    if not request.options.verify_ssl:
        parts.append("--insecure")

    if request.options.timeout != 5.0:
        parts.append(f"--max-time {request.options.timeout}")

    if request.options.proxy_url:
        parts.append(f"--proxy '{request.options.proxy_url}'")

    parts.append(f"'{new_url}'")

    return " \\\n  ".join(parts)

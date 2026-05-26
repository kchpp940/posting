"""Request build pipeline.

This module is the single entry point for turning the data collected from
the UI (URL, query params, headers, body, auth, options, etc.) into a
fully realised request that can be handed to httpx.

The pipeline is split into small, pure stages:

1. ``apply_template`` - resolve variable placeholders in the request
   model, substitute path parameters into the URL and ensure a protocol
   is present. This mutates the request model in place.
2. ``body_to_httpx_args`` - translate a ``RequestBody`` into the kwargs
   that ``httpx.build_request`` expects for the body.
3. ``to_httpx_auth`` - translate an ``Auth`` model into an ``httpx.Auth``.
4. ``build_httpx_client_kwargs`` - produce the kwargs that should be
   forwarded to ``httpx.AsyncClient`` for this request. The caller is
   responsible for the lifetime of the client.
5. ``build_httpx_request`` - turn a fully realised ``RequestModel`` into
   an ``httpx.Request``.

Keeping these steps in one module means UI widgets only have to know how
to collect their input into the collection-layer models; the details of
variable substitution, path-parameter handling and httpx assembly live
in one place and can be unit tested independently of the Textual UI.
"""

from __future__ import annotations

from string import Template
from typing import Any

import httpx

from posting.collection import Auth, RequestBody, RequestModel
from posting.tuple_to_multidict import tuples_to_dict
from posting.types import CertTypes
from posting.urls import ensure_protocol, substitute_path_params
from posting.variables import SubstitutionError


def apply_template(request: RequestModel, variables: dict[str, Any]) -> None:
    """Resolve variable placeholders and path parameters on ``request``.

    The model is mutated in place. Raises ``SubstitutionError`` when a
    referenced variable is not defined.
    """

    def _substitute(value: str) -> str:
        return Template(value).substitute(variables)

    try:
        if request.path_params:
            for param in request.path_params:
                param.value = _substitute(param.value)

        request.url = _substitute(request.url)
        request.description = _substitute(request.description)
        request.options.proxy_url = _substitute(request.options.proxy_url)

        if request.body:
            if request.body.content:
                request.body.content = _substitute(request.body.content)
            if request.body.form_data:
                for item in request.body.form_data:
                    item.name = _substitute(item.name)
                    item.value = _substitute(item.value)

        for header in request.headers:
            header.name = _substitute(header.name)
            header.value = _substitute(header.value)

        for param in request.params:
            param.name = _substitute(param.name)
            param.value = _substitute(param.value)

        if request.auth is not None:
            if request.auth.basic is not None:
                request.auth.basic.username = _substitute(
                    request.auth.basic.username
                )
                request.auth.basic.password = _substitute(
                    request.auth.basic.password
                )
            if request.auth.digest is not None:
                request.auth.digest.username = _substitute(
                    request.auth.digest.username
                )
                request.auth.digest.password = _substitute(
                    request.auth.digest.password
                )
            if request.auth.bearer_token is not None:
                request.auth.bearer_token.token = _substitute(
                    request.auth.bearer_token.token
                )

        if request.path_params:
            substitutions = {p.name: p.value for p in request.path_params}
            request.url = substitute_path_params(request.url, substitutions)

        request.url = ensure_protocol(request.url)
    except (KeyError, ValueError) as exc:
        raise SubstitutionError(f"Variable not defined: {exc}")


def body_to_httpx_args(body: RequestBody | None) -> dict[str, Any]:
    """Translate a ``RequestBody`` into kwargs for ``httpx.build_request``.

    Returns an empty dict when ``body`` is ``None`` or has neither content
    nor form data.
    """
    if body is None:
        return {}
    httpx_args: dict[str, Any] = {}
    if body.content:
        httpx_args["content"] = body.content
    if body.form_data:
        httpx_args["data"] = tuples_to_dict(
            [(item.name, item.value) for item in body.form_data if item.enabled]
        )
    return httpx_args


def to_httpx_auth(auth: Auth | None) -> httpx.Auth | None:
    """Translate the collection-layer ``Auth`` model into an ``httpx.Auth``."""
    if auth is None or auth.type is None:
        return None
    if auth.type == "basic":
        assert auth.basic is not None
        return httpx.BasicAuth(auth.basic.username, auth.basic.password)
    if auth.type == "digest":
        assert auth.digest is not None
        return httpx.DigestAuth(auth.digest.username, auth.digest.password)
    if auth.type == "bearer_token":
        # Local import avoids a module-level circular import in ``auth.py``
        # while keeping the behaviour identical.
        from posting.auth import HttpxBearerTokenAuth

        assert auth.bearer_token is not None
        return HttpxBearerTokenAuth(auth.bearer_token.token)
    return None


def build_httpx_client_kwargs(
    request: RequestModel,
    *,
    ca_bundle: str | None = None,
    cert: CertTypes | None = None,
) -> dict[str, Any]:
    """Return the kwargs for constructing an ``httpx.AsyncClient``.

    ``verify`` honours the request's ``verify_ssl`` option, falling back
    to a caller-supplied CA bundle when verification is enabled.
    """
    verify_ssl = request.options.verify_ssl
    verify: str | bool = verify_ssl
    if verify_ssl and ca_bundle is not None:
        verify = ca_bundle

    kwargs: dict[str, Any] = {
        "verify": verify,
        "proxy": request.options.proxy_url or None,
        "timeout": request.options.timeout,
        "auth": to_httpx_auth(request.auth),
    }
    if cert:
        kwargs["cert"] = cert
    return kwargs


def build_httpx_request(
    request: RequestModel, client: httpx.AsyncClient
) -> httpx.Request:
    """Translate a fully realised ``RequestModel`` into an ``httpx.Request``."""
    headers = httpx.Headers(
        [(header.name, header.value) for header in request.headers if header.enabled]
    )
    kwargs: dict[str, Any] = {
        "method": request.method,
        "url": request.url,
        "headers": headers,
        "params": httpx.QueryParams(
            [(param.name, param.value) for param in request.params if param.enabled]
        ),
        "cookies": httpx.Cookies(
            [
                (cookie.name, cookie.value)
                for cookie in request.cookies
                if cookie.enabled
            ]
        ),
    }
    kwargs.update(body_to_httpx_args(request.body))
    return client.build_request(**kwargs)

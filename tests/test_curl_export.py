import pytest
from posting.collection import (
    RequestModel,
    Header,
    QueryParam,
    Auth,
    FormItem,
    Cookie,
    Options,
    RequestBody,
)


@pytest.fixture
def basic_request():
    """Fixture providing a basic request model for testing."""
    return RequestModel(
        name="Test Request", method="GET", url="https://example.com/api"
    )


def test_simple_get_request():
    """Test a simple GET request with no parameters."""
    request = RequestModel(
        name="Simple GET", method="GET", url="https://example.com/api"
    )

    expected = "curl \\\n  'https://example.com/api'"
    assert request.to_curl() == expected


def test_post_request_with_body():
    """Test a POST request with a JSON body."""
    request = RequestModel(
        name="POST with body",
        method="POST",
        url="https://example.com/api/users",
        body=RequestBody(content='{"name": "John Doe", "email": "john@example.com"}'),
    )

    expected = 'curl \\\n  -X POST \\\n  -d \'{"name": "John Doe", "email": "john@example.com"}\' \\\n  \'https://example.com/api/users\''
    assert request.to_curl() == expected


def test_request_with_headers():
    """Test a request with custom headers."""
    request = RequestModel(
        name="Request with headers",
        method="GET",
        url="https://example.com/api",
        headers=[
            Header(name="Content-Type", value="application/json"),
            Header(name="Authorization", value="Bearer token123"),
            Header(name="Disabled-Header", value="value", enabled=False),
        ],
    )

    expected = "curl \\\n  -H 'Content-Type: application/json' \\\n  -H 'Authorization: Bearer token123' \\\n  'https://example.com/api'"
    assert request.to_curl() == expected


def test_request_with_query_params():
    """Test a request with query parameters."""
    request = RequestModel(
        name="Request with query params",
        method="GET",
        url="https://example.com/api/search",
        params=[
            QueryParam(name="q", value="test query"),
            QueryParam(name="page", value="1"),
            QueryParam(name="disabled", value="true", enabled=False),
        ],
    )

    expected = "curl \\\n  'https://example.com/api/search?q=test+query&page=1'"
    assert request.to_curl() == expected


def test_request_with_existing_query_params():
    """Test a request with existing query parameters in the URL."""
    request = RequestModel(
        name="Request with existing query params",
        method="GET",
        url="https://example.com/api/search?existing=value",
        params=[
            QueryParam(name="q", value="test query"),
            QueryParam(name="page", value="1"),
        ],
    )

    expected = (
        "curl \\\n  'https://example.com/api/search?existing=value&q=test+query&page=1'"
    )
    assert request.to_curl() == expected


def test_request_with_url_fragment():
    """Test a request with a URL fragment."""
    request = RequestModel(
        name="Request with URL fragment",
        method="GET",
        url="https://example.com/api/docs#section1",
        params=[QueryParam(name="version", value="1.0")],
    )

    expected = "curl \\\n  'https://example.com/api/docs?version=1.0#section1'"
    assert request.to_curl() == expected


def test_request_with_basic_auth():
    """Test a request with basic authentication."""
    request = RequestModel(
        name="Request with basic auth",
        method="GET",
        url="https://example.com/api/secure",
        auth=Auth.basic_auth("username", "password"),
    )

    expected = (
        "curl \\\n  -u 'username:password' \\\n  'https://example.com/api/secure'"
    )
    assert request.to_curl() == expected


def test_request_with_digest_auth():
    """Test a request with digest authentication."""
    request = RequestModel(
        name="Request with digest auth",
        method="GET",
        url="https://example.com/api/secure",
        auth=Auth.digest_auth("username", "password"),
    )

    expected = "curl \\\n  --digest -u 'username:password' \\\n  'https://example.com/api/secure'"
    assert request.to_curl() == expected


def test_request_with_cookies():
    """Test a request with cookies."""
    request = RequestModel(
        name="Request with cookies",
        method="GET",
        url="https://example.com/api",
        cookies=[
            Cookie(name="session", value="abc123"),
            Cookie(name="preference", value="dark-mode"),
            Cookie(name="disabled", value="value", enabled=False),
        ],
    )

    expected = "curl \\\n  --cookie 'session=abc123' \\\n  --cookie 'preference=dark-mode' \\\n  'https://example.com/api'"
    assert request.to_curl() == expected


def test_request_with_form_data():
    """Test a request with form data."""
    request = RequestModel(
        name="Request with form data",
        method="POST",
        url="https://example.com/api/form",
        body=RequestBody(
            form_data=[
                FormItem(name="name", value="John Doe"),
                FormItem(name="email", value="john@example.com"),
                FormItem(name="disabled", value="value", enabled=False),
            ]
        ),
    )

    expected = "curl \\\n  -X POST \\\n  -d 'name=John Doe' \\\n  -d 'email=john@example.com' \\\n  'https://example.com/api/form'"
    assert request.to_curl() == expected


def test_request_with_options():
    """Test a request with custom options."""
    request = RequestModel(
        name="Request with options",
        method="GET",
        url="https://example.com/api",
        options=Options(
            follow_redirects=False,
            verify_ssl=False,
            timeout=10.0,
            proxy_url="http://proxy.example.com:8080",
        ),
    )

    expected = "curl \\\n  --no-location \\\n  --insecure \\\n  --max-time 10.0 \\\n  --proxy 'http://proxy.example.com:8080' \\\n  'https://example.com/api'"
    assert request.to_curl() == expected


def test_complex_request():
    """Test a complex request with multiple components."""
    request = RequestModel(
        name="Complex request",
        method="POST",
        url="https://example.com/api/users?existing=value#section",
        headers=[
            Header(name="Content-Type", value="application/json"),
            Header(name="Authorization", value="Bearer token123"),
        ],
        params=[
            QueryParam(name="q", value="test query"),
            QueryParam(name="page", value="1"),
        ],
        body=RequestBody(content='{"name": "John Doe", "email": "john@example.com"}'),
        auth=Auth.basic_auth("username", "password"),
        cookies=[Cookie(name="session", value="abc123")],
        options=Options(verify_ssl=False),
    )

    expected = "curl \\\n  -X POST \\\n  -H 'Content-Type: application/json' \\\n  -H 'Authorization: Bearer token123' \\\n  -d '{\"name\": \"John Doe\", \"email\": \"john@example.com\"}' \\\n  -u 'username:password' \\\n  --cookie 'session=abc123' \\\n  --insecure \\\n  'https://example.com/api/users?existing=value&q=test+query&page=1#section'"
    assert request.to_curl() == expected


def test_special_characters_in_url_and_params():
    """Test handling of special characters in URL and parameters."""
    request = RequestModel(
        name="Special characters",
        method="GET",
        url="https://example.com/api/search",
        params=[
            QueryParam(name="q", value="special chars: !@#$%^&*()"),
            QueryParam(name="filter", value="name=John Doe"),
        ],
    )

    expected = "curl \\\n  'https://example.com/api/search?q=special+chars%3A+%21%40%23%24%25%5E%26%2A%28%29&filter=name%3DJohn+Doe'"
    assert request.to_curl() == expected


def test_round_trip_export_import_export():
    """Test round-trip: Export -> Import -> Export preserves semantics."""
    import shlex
    try:
        from posting.importing.curl import CurlImport
    except ImportError:
        # If import fails (e.g., missing textual dependencies), skip this test
        import pytest
        pytest.skip("posting.importing.curl not available")

    # Create a request model with various features
    original_req = RequestModel(
        name="Test",
        method="POST",
        url="https://example.com/api",
        headers=[
            Header(name="Content-Type", value="application/json"),
            Header(name="X-Custom", value='value with "quotes"'),
        ],
        body=RequestBody(content='{"key": "value with \'quotes\'"}'),
        params=[QueryParam(name="key", value="value1"), QueryParam(name="key", value="value2")],
        auth=Auth.bearer_token_auth("my-token-123"),
    )

    # Export
    exported_curl1 = original_req.to_curl()

    # Verify exported curl can be parsed
    tokens1 = shlex.split(exported_curl1)
    assert len(tokens1) > 0

    # Import
    imp = CurlImport(exported_curl1)
    imported_req = imp.to_request_model()

    # Re-export
    exported_curl2 = imported_req.to_curl()

    # Verify re-exported curl can be parsed
    tokens2 = shlex.split(exported_curl2)
    assert len(tokens2) > 0

    # Compare
    assert original_req.method == imported_req.method
    assert original_req.url == imported_req.url
    assert [(h.name, h.value) for h in original_req.headers if h.enabled] == [
        (h.name, h.value) for h in imported_req.headers if h.enabled
    ]
    assert [(p.name, p.value) for p in original_req.params] == [
        (p.name, p.value) for p in imported_req.params
    ]
    if original_req.body and original_req.body.content:
        assert original_req.body.content == imported_req.body.content


def test_export_shell_quoting_header_with_quotes():
    """Test that headers with quotes are properly quoted for shell."""
    import shlex
    try:
        from posting.importing.curl import CurlImport
    except ImportError:
        import pytest
        pytest.skip("posting.importing.curl not available")

    header_value = 'value with "double" and \'single\' quotes'
    request = RequestModel(
        name="Test",
        method="GET",
        url="https://example.com",
        headers=[Header(name="X-Custom", value=header_value)],
    )

    curl_out = request.to_curl()

    # Verify the output can be parsed back by shlex
    tokens = shlex.split(curl_out)
    assert len(tokens) > 0

    # Verify header value is preserved after round-trip
    imp = CurlImport(curl_out)
    req = imp.to_request_model()
    headers = [(h.name, h.value) for h in req.headers if h.enabled]
    assert ("X-Custom", header_value) in headers


def test_export_shell_quoting_body_with_quotes():
    """Test that body with quotes is properly quoted for shell."""
    import shlex
    try:
        from posting.importing.curl import CurlImport
    except ImportError:
        import pytest
        pytest.skip("posting.importing.curl not available")

    body_content = '{"key": "value with \'quotes\'"}'
    request = RequestModel(
        name="Test",
        method="POST",
        url="https://example.com",
        body=RequestBody(content=body_content),
    )

    curl_out = request.to_curl()

    # Verify the output can be parsed back by shlex
    tokens = shlex.split(curl_out)
    assert len(tokens) > 0

    # Verify body content is preserved after round-trip
    imp = CurlImport(curl_out)
    req = imp.to_request_model()
    assert req.body is not None
    assert req.body.content == body_content


def test_export_extra_args_parsing():
    """Test that extra_args are properly parsed and included."""
    import shlex

    request = RequestModel(
        name="Test",
        method="GET",
        url="https://example.com",
    )

    extra_args = "--insecure --max-time 10 --proxy 'http://proxy:8080'"
    curl_out = request.to_curl(extra_args=extra_args)

    # Verify the output can be parsed back by shlex
    tokens = shlex.split(curl_out)
    assert len(tokens) > 0

    # Verify extra args are correctly included
    assert "--insecure" in tokens
    assert "--max-time" in tokens
    assert "10" in tokens
    assert "--proxy" in tokens
    assert "http://proxy:8080" in tokens


def test_export_bearer_token_auth():
    """Test that bearer token auth is properly exported."""
    import shlex

    request = RequestModel(
        name="Test",
        method="GET",
        url="https://example.com",
        auth=Auth.bearer_token_auth("my-secret-token"),
    )

    curl_out = request.to_curl()

    # Verify the output can be parsed back by shlex
    tokens = shlex.split(curl_out)
    assert len(tokens) > 0

    # Verify bearer token header is present
    assert "Authorization: Bearer my-secret-token" in curl_out


def test_export_multipart_form_data():
    """Test that multipart form data uses -F flag."""
    import shlex

    request = RequestModel(
        name="Test",
        method="POST",
        url="https://example.com",
        headers=[Header(name="Content-Type", value="multipart/form-data")],
        body=RequestBody(
            form_data=[
                FormItem(name="file", value="test.txt"),
                FormItem(name="desc", value="My File"),
            ]
        ),
    )

    curl_out = request.to_curl()

    # Verify the output can be parsed back by shlex
    tokens = shlex.split(curl_out)
    assert len(tokens) > 0

    # Verify -F flags are used (not -d)
    f_indices = [i for i, t in enumerate(tokens) if t == "-F"]
    assert len(f_indices) == 2
    assert tokens[f_indices[0] + 1] == "file=test.txt"
    assert tokens[f_indices[1] + 1] == "desc=My File"

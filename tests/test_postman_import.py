from pathlib import Path
import tempfile
import shutil

import pytest

from posting.collection import Collection, Options, QueryParam, RequestModel, Scripts
from posting.importing.postman import Variable, import_postman_spec


SAMPLE_POSTMAN_SPEC = "tests/sample-importable-collections/test-postman-collection.json"


def test_import_postman_spec_output_existing_collection():
    """Test Postman import into an explicit --output directory."""
    with tempfile.TemporaryDirectory() as tmpdir:
        output_path = Path(tmpdir) / "my-collection"
        collection, postman_collection = import_postman_spec(
            spec_path=SAMPLE_POSTMAN_SPEC,
            output_path=output_path,
        )

        assert collection == Collection(
            path=output_path,
            name="Test API",
            requests=[],
            children=[
                Collection(
                    path=output_path / "Users",
                    name="Users",
                    requests=[
                        RequestModel(
                            name="Get Users",
                            description="",
                            method="GET",
                            url="$HOST/api/users",
                            path=output_path / "Users/GetUsers.posting.yaml",
                            body=None,
                            auth=None,
                            headers=[],
                            params=[
                                QueryParam(
                                    name="email", value="example@gmail.com", enabled=True
                                ),
                                QueryParam(
                                    name="relations",
                                    value="organization,impersonating_user",
                                    enabled=True,
                                ),
                            ],
                            cookies=[],
                            posting_version="2.6.0",
                            scripts=Scripts(setup=None, on_request=None, on_response=None),
                            options=Options(
                                follow_redirects=True,
                                verify_ssl=True,
                                attach_cookies=True,
                                proxy_url="",
                                timeout=5.0,
                            ),
                        )
                    ],
                    children=[
                        Collection(
                            path=output_path / "Users/User Details",
                            name="User Details",
                            requests=[
                                RequestModel(
                                    name="Get User",
                                    description="",
                                    method="GET",
                                    url="$BASE_URL/users/{id}",
                                    path=output_path / "Users/User Details/GetUser.posting.yaml",
                                    body=None,
                                    auth=None,
                                    headers=[],
                                    params=[],
                                    cookies=[],
                                    posting_version="2.6.0",
                                    scripts=Scripts(
                                        setup=None, on_request=None, on_response=None
                                    ),
                                    options=Options(
                                        follow_redirects=True,
                                        verify_ssl=True,
                                        attach_cookies=True,
                                        proxy_url="",
                                        timeout=5.0,
                                    ),
                                )
                            ],
                            children=[],
                            readme=None,
                        )
                    ],
                    readme=None,
                )
            ],
            readme="# Test API\n\nA test API\n\nVersion: 2.0.0",
        )

        assert postman_collection.variable == [
            Variable(key="baseUrl", value="https://api.example.com")
        ]

        collection.save_to_disk(collection.path)

        assert output_path.exists()
        assert (output_path / "Users").exists()
        assert (output_path / "Users/User Details").exists()
        assert (output_path / "Users/GetUsers.posting.yaml").exists()


def test_import_postman_spec_preserve_directory_names():
    """Test that Postman import preserves original directory names (not slugified)."""
    with tempfile.TemporaryDirectory() as tmpdir:
        output_path = Path(tmpdir) / "test-output"
        collection, _ = import_postman_spec(
            spec_path=SAMPLE_POSTMAN_SPEC,
            output_path=output_path,
        )

        collection.save_to_disk(collection.path)

        users_dirs = [d for d in output_path.iterdir() if d.is_dir()]
        users_dir_names = [d.name for d in users_dirs]
        assert "Users" in users_dir_names
        assert (output_path / "Users").exists()

        user_details_dirs = [d for d in (output_path / "Users").iterdir() if d.is_dir()]
        user_details_names = [d.name for d in user_details_dirs]
        assert "User Details" in user_details_names

        request_files = list((output_path / "Users").glob("*.posting.yaml"))
        request_file_names = [f.name for f in request_files]
        assert "GetUsers.posting.yaml" in request_file_names


def test_import_postman_spec_into_existing_directory_no_uses_check_disk():
    """Test that importing into an existing directory doesn't overwrite existing files."""
    with tempfile.TemporaryDirectory() as tmpdir:
        output_path = Path(tmpdir) / "existing-collection"
        output_path.mkdir(parents=True)

        existing_file = output_path / "GetUsers.posting.yaml"
        existing_file.write_text("existing content")

        spec = {
            "info": {"name": "Test API", "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"},
            "item": [
                {
                    "name": "Get Users",
                    "request": {"method": "GET", "url": "https://api.example.com/users"},
                }
            ],
        }
        spec_path = Path(tmpdir) / "test-spec.json"
        import json
        spec_path.write_text(json.dumps(spec))

        collection, _ = import_postman_spec(
            spec_path=spec_path,
            output_path=output_path,
        )

        collection.save_to_disk(collection.path)

        request_files = sorted(output_path.glob("GetUsers*.posting.yaml"))
        request_file_names = [f.name for f in request_files]

        assert "GetUsers.posting.yaml" in request_file_names
        assert "GetUsers-01.posting.yaml" in request_file_names
        assert existing_file.read_text() == "existing content"


def test_import_postman_spec_default_directory_preserve_style(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Test that default output directory uses preserve style (not slugified)."""
    from posting import locations

    def mock_default_collection_directory():
        return tmp_path / "collections"

    monkeypatch.setattr(
        locations, "default_collection_directory", mock_default_collection_directory
    )

    spec_name = "Test Postman Collection 2024"
    spec_path = tmp_path / f"{spec_name}.json"
    shutil.copy(SAMPLE_POSTMAN_SPEC, spec_path)

    collection, _ = import_postman_spec(spec_path=spec_path, output_path=None)

    expected_dir = tmp_path / "collections" / spec_name
    assert collection.path == expected_dir
    assert expected_dir.exists()
    assert not (tmp_path / "collections" / "test-postman-collection-2024").exists()

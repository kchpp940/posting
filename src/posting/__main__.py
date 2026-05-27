"""The main entry point for the Posting CLI."""

from pathlib import Path
import click
import os

from click_default_group import DefaultGroup
from rich.console import Console

from posting.app import Posting
from posting.cli_errors import handle_cli_errors
from posting.errors import (
    FileError,
    ImportError as PostingImportError,
    InternalError,
    ParameterError,
    ValidationError,
)
from posting.collection import Collection
from posting.config import Settings
from posting.locations import (
    config_file,
    default_collection_directory,
    theme_directory,
)
from posting.variables import load_variables


def create_config_file() -> None:
    f = config_file()
    if f.exists():
        return

    try:
        f.touch()
    except OSError:
        pass


def create_default_collection() -> Path:
    f = default_collection_directory()
    if f.exists():
        return f

    try:
        f.mkdir(parents=True)
    except OSError:
        pass

    return f


@click.group(cls=DefaultGroup, default="default", default_if_no_args=True)
def cli() -> None:
    """A TUI for testing HTTP APIs."""


@cli.command()
@click.option(
    "--collection",
    "-c",
    type=click.Path(exists=True),
    help="Path to the collection directory",
)
@click.option(
    "--env",
    "-e",
    type=click.Path(exists=True),
    help="Path to the .env environment file(s)",
    multiple=True,
)
@handle_cli_errors
def default(collection: str | None = None, env: tuple[str, ...] = ()) -> None:
    create_config_file()
    default_collection = create_default_collection()
    collection_path = Path(collection) if collection else default_collection
    app = make_posting(
        collection=collection_path,
        env=env,
        using_default_collection=collection is None,
    )
    app.run()


@cli.command()
@click.argument(
    "thing_to_locate",
)
def locate(thing_to_locate: str) -> None:
    if thing_to_locate == "config":
        print("Config file:")
        print(config_file())
    elif thing_to_locate == "collection":
        print("Default collection directory:")
        print(default_collection_directory())
    elif thing_to_locate == "themes":
        print("Themes directory:")
        print(theme_directory())
    else:
        # This shouldn't happen because the type annotation should enforce that
        # the only valid options are "config" and "collection".
        print(f"Unknown thing to locate: {thing_to_locate!r}")


@cli.command(name="import")
@click.argument("spec_path", type=click.Path(exists=True))
@click.option(
    "--output",
    "-o",
    type=click.Path(),
    help="Path to save the imported collection",
    default=None,
)
@click.option(
    "--type", "-t", default="openapi", help="Specify spec type [openapi, postman]"
)
@handle_cli_errors
def import_spec(spec_path: str, output: str | None, type: str) -> None:
    """Import an OpenAPI specification into a Posting collection."""
    console = Console()
    console.print(
        "Importing is currently an experimental feature.", style="bold yellow"
    )

    output_path = Path(output) if output else None
    type_lower = type.lower()

    if type_lower not in {"openapi", "postman"}:
        raise ParameterError(
            message=f"Unknown spec type: {type!r}",
            details="Valid types are: openapi, postman",
        )

    if type_lower == "openapi":
        from posting.importing.open_api import import_openapi_spec

        spec_type = "OpenAPI"
        try:
            collection = import_openapi_spec(spec_path)
        except Exception as e:
            raise PostingImportError(
                message=f"Failed to import OpenAPI spec from {spec_path!r}",
                details=str(e),
            ) from e

        if output_path is None:
            output_path = Path(default_collection_directory()) / f"{collection.name}"

        output_path.mkdir(parents=True, exist_ok=True)
        collection.path = output_path
        collection.save_to_disk(output_path)
    else:
        from posting.importing.postman import create_env_file, import_postman_spec

        spec_type = "Postman"
        try:
            collection, postman_collection = import_postman_spec(spec_path, output)
        except Exception as e:
            raise PostingImportError(
                message=f"Failed to import Postman collection from {spec_path!r}",
                details=str(e),
            ) from e

        if output_path is None:
            output_path = Path(default_collection_directory()) / f"{collection.name}"

        output_path.mkdir(parents=True, exist_ok=True)
        collection.path = output_path
        collection.save_to_disk(output_path)

        env_file = create_env_file(
            output_path, f"{collection.name}.env", postman_collection.variable
        )
        console.print(f"Created environment file {str(env_file)!r}.")

    console.print(
        f"[green]Successfully imported {spec_type!r} spec to {str(output_path)!r}[/green]"
    )


@cli.command(name="sponsors")
def sponsors() -> None:
    """Show the list of sponsors."""
    print("Thanks to everyone below who contributed to the development of Posting 🚀\n")

    # Sponsors are added to the list below, name on the left, description on the right
    sponsors = [
        ("Michael Howard", "https://github.com/elithper"),
    ]
    for sponsor in sponsors:
        print(f"{sponsor[0]} - {sponsor[1]}")

    print()
    print("If you'd like to sponsor the development of Posting, please visit:")
    print("https://github.com/sponsors/darrenburns")


def make_posting(
    collection: Path,
    env: tuple[str, ...] = (),
    using_default_collection: bool = False,
) -> Posting:
    """Return a Posting instance with the given collection and environment."""
    try:
        collection_tree = Collection.from_directory(str(collection.resolve()))
    except Exception as e:
        raise FileError(
            message=f"Failed to load collection from {str(collection)!r}",
            details=str(e),
        ) from e

    # if env empty then load current directory posting.env file if it exists
    if not env and os.path.exists("posting.env"):
        env = ("posting.env",)

    try:
        env_paths = tuple(Path(e).resolve() for e in env)
        settings = Settings(_env_file=env_paths)  # type: ignore[call-arg]
        load_variables(env_paths, settings.use_host_environment, avoid_cache=True)
    except Exception as e:
        raise FileError(
            message="Failed to load environment files",
            details=str(e),
        ) from e

    try:
        return Posting(settings, env_paths, collection_tree, not using_default_collection)
    except Exception as e:
        raise InternalError(
            message="Failed to initialize Posting application",
            details=str(e),
        ) from e


if __name__ == "__main__":
    cli()

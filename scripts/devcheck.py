#!/usr/bin/env python3
"""Posting development checks - layered project validation for release.

Layers:
    - baseline (default): Must pass for every PR/release - consistency checks
    - strict:           Optional, includes lint/type checks for clean code

Baseline Checks (must pass, block on failure):
    1. Collection schema validation against sample files
    2. Collection directory loading
    3. CLI help documentation consistency with source code
    4. Package entry point consistency (pyproject.toml vs source)
    5. Config schema validation
    6. Makefile/pyproject/CI command consistency

Strict Checks (with baseline threshold, block on NEW issues):
    7. ruff linting and formatting (threshold-based)
    8. type checking (mypy/pyright) (threshold-based)

Baseline File:
    .devcheck-baseline.toml - stores threshold counts for strict checks
    Use --update-baseline to update after fixing issues.

Usage:
    python scripts/devcheck.py [check_name ...]
    python scripts/devcheck.py --baseline          # Run baseline checks (default)
    python scripts/devcheck.py --strict            # Run all checks with baseline thresholds
    python scripts/devcheck.py --update-baseline   # Update baseline threshold counts
    python scripts/devcheck.py --list              # List all available checks
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "src" / "posting"
TESTS_DIR = ROOT / "tests"
SAMPLE_COLLECTIONS_DIR = TESTS_DIR / "sample-collections"
BASELINE_FILE = ROOT / ".devcheck-baseline.toml"


@dataclass
class BaselineConfig:
    ruff_errors: int | None = None
    type_errors: int | None = None

    @classmethod
    def load(cls) -> "BaselineConfig":
        if not BASELINE_FILE.exists():
            return cls()
        with open(BASELINE_FILE, "rb") as f:
            data = tomllib.load(f)
        strict = data.get("strict", {})
        return cls(
            ruff_errors=strict.get("ruff_errors"),
            type_errors=strict.get("type_errors"),
        )

    def save(self) -> None:
        import tomli_w

        data = {
            "strict": {
                "ruff_errors": self.ruff_errors,
                "type_errors": self.type_errors,
            }
        }
        with open(BASELINE_FILE, "wb") as f:
            tomli_w.dump(data, f)


@dataclass
class CheckResult:
    name: str
    passed: bool
    message: str = ""
    details: list[str] = field(default_factory=list)


CheckFunction = Callable[[BaselineConfig | None], CheckResult]


def run(cmd: list[str], **kwargs) -> subprocess.CompletedProcess:
    """Run a command and return the result."""
    return subprocess.run(
        cmd,
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        **kwargs,
    )


def count_ruff_errors() -> tuple[int, list[str]]:
    """Run ruff and return (error_count, error_lines)."""
    result = run(
        ["uv", "run", "ruff", "check", "src/posting", "tests", "--quiet", "--no-fix"]
    )
    lines = result.stdout.strip().splitlines() + result.stderr.strip().splitlines()
    error_lines = [l for l in lines if l.strip() and not l.startswith("Found")]
    return len(error_lines), lines


def count_type_errors() -> tuple[int, list[str]]:
    """Run type checker and return (error_count, error_lines)."""
    errors: list[str] = []
    error_count = 0

    mypy_available = run(["uv", "run", "mypy", "--version"]).returncode == 0
    if mypy_available:
        result = run(["uv", "run", "mypy", "src/posting"])
        all_lines = result.stdout.strip().splitlines() + result.stderr.strip().splitlines()
        errors = [l for l in all_lines if l.strip()]
        for line in all_lines:
            if line.startswith("Found") and "error" in line:
                try:
                    error_count = int(line.split()[1])
                except (IndexError, ValueError):
                    error_count = sum(1 for l in all_lines if ": error:" in l)
                break
        return error_count, errors

    pyright_available = run(["uv", "run", "pyright", "--version"]).returncode == 0
    if pyright_available:
        result = run(["uv", "run", "pyright"])
        all_lines = result.stdout.strip().splitlines() + result.stderr.strip().splitlines()
        errors = [l for l in all_lines if l.strip()]
        for line in all_lines:
            if "error" in line and "(" in line and ")" in line:
                try:
                    error_count = int(line.split("(")[1].split(" ")[0])
                except (IndexError, ValueError):
                    pass
                break
        return error_count, errors

    return -1, ["No type checker installed"]


def check_tool_available(tool_name: str, install_hint: str) -> CheckResult | None:
    """Check if a tool is available, return a failing CheckResult if not."""
    result = run(["uv", "run", tool_name, "--version"])
    if result.returncode != 0:
        return CheckResult(
            tool_name,
            False,
            f"{tool_name} is not installed",
            [
                f"Install with: {install_hint}",
                f"Or add it to the dev dependency group in pyproject.toml",
            ],
        )
    return None


def check_ruff(baseline: BaselineConfig | None = None, verbose: bool = False) -> CheckResult:
    """Check ruff linting - blocks on NEW issues compared to baseline."""
    tool_check = check_tool_available(
        "ruff",
        "uv add --dev ruff",
    )
    if tool_check is not None:
        return tool_check

    error_count, error_lines = count_ruff_errors()

    if error_count == 0:
        return CheckResult("ruff", True, "All ruff checks passed")

    baseline_count = baseline.ruff_errors if baseline else None

    if baseline_count is None:
        return CheckResult(
            "ruff",
            False,
            f"Found {error_count} ruff errors (no baseline set)",
            error_lines if verbose else [],
        )

    if error_count > baseline_count:
        new_issues = error_count - baseline_count
        return CheckResult(
            "ruff",
            False,
            f"Found {error_count} ruff errors ({new_issues} NEW since baseline!)",
            [
                f"Baseline: {baseline_count} errors",
                f"Current:  {error_count} errors",
                f"⚠️ {new_issues} NEW issue(s) - must fix!",
            ]
            + (error_lines[:20] if verbose else []),
        )

    if error_count < baseline_count:
        fixed = baseline_count - error_count
        return CheckResult(
            "ruff",
            True,
            f"Found {error_count} ruff errors ({fixed} fixed since baseline - run --update-baseline)",
        )

    return CheckResult(
        "ruff",
        True,
        f"Found {error_count} ruff errors (same as baseline - OK)",
    )


def check_type_check(baseline: BaselineConfig | None = None, verbose: bool = False) -> CheckResult:
    """Check type annotations - blocks on NEW issues compared to baseline."""
    mypy_available = run(["uv", "run", "mypy", "--version"]).returncode == 0
    pyright_available = run(["uv", "run", "pyright", "--version"]).returncode == 0

    if not mypy_available and not pyright_available:
        return CheckResult(
            "type-check",
            False,
            "No type checker installed (mypy or pyright required)",
            [
                "Install mypy:   uv add --dev mypy",
                "Install pyright: uv add --dev pyright",
                "Then run: uv run python scripts/devcheck.py --update-baseline",
            ],
        )

    error_count, error_lines = count_type_errors()

    if error_count == 0:
        return CheckResult(
            "type-check",
            True,
            f"Type checking passed with {'mypy' if mypy_available else 'pyright'}",
        )

    baseline_count = baseline.type_errors if baseline else None

    if baseline_count is None:
        return CheckResult(
            "type-check",
            False,
            f"Found {error_count} type errors (no baseline set)",
            error_lines[:20] if verbose else [],
        )

    if error_count > baseline_count:
        new_issues = error_count - baseline_count
        return CheckResult(
            "type-check",
            False,
            f"Found {error_count} type errors ({new_issues} NEW since baseline!)",
            [
                f"Baseline: {baseline_count} errors",
                f"Current:  {error_count} errors",
                f"⚠️ {new_issues} NEW issue(s) - must fix!",
            ]
            + (error_lines[:20] if verbose else []),
        )

    if error_count < baseline_count:
        fixed = baseline_count - error_count
        return CheckResult(
            "type-check",
            True,
            f"Found {error_count} type errors ({fixed} fixed since baseline - run --update-baseline)",
        )

    return CheckResult(
        "type-check",
        True,
        f"Found {error_count} type errors (same as baseline - OK)",
    )


def check_collection_schema(baseline: BaselineConfig | None = None) -> CheckResult:
    """Validate that collection sample files match the RequestModel schema."""
    from posting.collection import RequestModel
    from posting.yaml import load, Loader

    errors: list[str] = []
    yaml_files = list(SAMPLE_COLLECTIONS_DIR.rglob("*.posting.yaml"))

    if not yaml_files:
        return CheckResult(
            "collection-schema",
            False,
            "No sample collection files found",
        )

    for yaml_file in yaml_files:
        try:
            with open(yaml_file, "r") as f:
                data = load(f, Loader=Loader)
            RequestModel(**data)
        except Exception as e:
            rel_path = yaml_file.relative_to(ROOT)
            errors.append(f"{rel_path}: {e}")

    if errors:
        return CheckResult(
            "collection-schema",
            False,
            f"Found {len(errors)} invalid collection file(s)",
            errors,
        )
    return CheckResult(
        "collection-schema",
        True,
        f"All {len(yaml_files)} sample collection files validated successfully",
    )


def check_collection_load(baseline: BaselineConfig | None = None) -> CheckResult:
    """Check that sample collections can be loaded as Collection objects."""
    from posting.collection import Collection

    try:
        collection = Collection.from_directory(str(SAMPLE_COLLECTIONS_DIR))
        if not collection.requests and not collection.children:
            return CheckResult(
                "collection-load",
                False,
                "Sample collection directory loaded but contains no requests or children",
            )
        total_requests = len(collection.requests)
        for child in collection.children:
            total_requests += len(child.requests)
        return CheckResult(
            "collection-load",
            True,
            f"Sample collection loaded successfully with {total_requests} requests",
        )
    except Exception as e:
        return CheckResult(
            "collection-load",
            False,
            f"Failed to load sample collection: {e}",
        )


def check_cli_help(baseline: BaselineConfig | None = None) -> CheckResult:
    """Check CLI help consistency with source code and documentation."""
    errors: list[str] = []

    main_help = run(["uv", "run", "posting", "--help"])
    if main_help.returncode != 0:
        return CheckResult(
            "cli-help",
            False,
            "Failed to get main CLI help",
            main_help.stderr.strip().splitlines(),
        )

    help_text = main_help.stdout

    expected_commands = ["default", "import", "locate", "sponsors"]
    for cmd in expected_commands:
        if cmd not in help_text:
            errors.append(f"Missing command in help: {cmd}")

    import ast

    main_file = SRC_DIR / "__main__.py"
    tree = ast.parse(main_file.read_text())

    cli_commands: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            for decorator in node.decorator_list:
                if isinstance(decorator, ast.Call):
                    func = decorator.func
                    if isinstance(func, ast.Attribute) and func.attr == "command":
                        cmd_name = node.name
                        for keyword in decorator.keywords:
                            if keyword.arg == "name" and isinstance(keyword.value, ast.Constant):
                                cmd_name = keyword.value.value
                        cli_commands.add(cmd_name)

    source_commands = cli_commands | {"default"}

    for cmd in expected_commands:
        if cmd not in source_commands:
            errors.append(f"Command '{cmd}' documented but not found in source")

    docs_dir = ROOT / "docs"
    if docs_dir.exists():
        import re

        doc_commands: set[str] = set()
        for md_file in docs_dir.rglob("*.md"):
            content = md_file.read_text()
            matches = re.findall(r"`posting (\w+)", content)
            doc_commands.update(matches)

        for cmd in doc_commands:
            if cmd not in expected_commands and cmd != "locate":
                errors.append(
                    f"Command '{cmd}' referenced in docs but not in expected CLI commands"
                )

    for cmd in ["import", "locate", "sponsors"]:
        result = run(["uv", "run", "posting", cmd, "--help"])
        if result.returncode != 0:
            errors.append(f"Failed to get help for command '{cmd}'")

    if errors:
        return CheckResult(
            "cli-help",
            False,
            f"Found {len(errors)} CLI help consistency issue(s)",
            errors,
        )
    return CheckResult(
        "cli-help",
        True,
        f"CLI help consistent with source code (commands: {', '.join(sorted(expected_commands))})",
    )


def check_package_entry(baseline: BaselineConfig | None = None) -> CheckResult:
    """Check package entry point consistency between pyproject.toml and source."""
    import tomllib

    errors: list[str] = []

    with open(ROOT / "pyproject.toml", "rb") as f:
        pyproject = tomllib.load(f)

    scripts = pyproject.get("project", {}).get("scripts", {})
    if "posting" not in scripts:
        return CheckResult(
            "package-entry",
            False,
            "Missing 'posting' entry point in pyproject.toml",
        )

    entry_point = scripts["posting"]
    expected = "posting.__main__:cli"
    if entry_point != expected:
        errors.append(
            f"Entry point mismatch in pyproject.toml: expected '{expected}', got '{entry_point}'"
        )

    main_file = SRC_DIR / "__main__.py"
    if not main_file.exists():
        errors.append(f"Missing main file: {main_file.relative_to(ROOT)}")
    else:
        content = main_file.read_text()
        if "def cli(" not in content:
            errors.append("'cli' function not found in __main__.py")
        if 'if __name__ == "__main__":' not in content:
            errors.append("Missing __main__ guard in __main__.py")
        if "cli()" not in content:
            errors.append("cli() not called in __main__.py")

    init_file = SRC_DIR / "__init__.py"
    if not init_file.exists():
        errors.append(f"Missing __init__.py: {init_file.relative_to(ROOT)}")
    else:
        content = init_file.read_text()
        expected_exports = [
            "Auth",
            "Cookie",
            "Header",
            "QueryParam",
            "RequestBody",
            "RequestModel",
            "FormItem",
            "Options",
            "Scripts",
            "Posting",
        ]
        for export in expected_exports:
            if f'"{export}"' not in content and f"'{export}'" not in content:
                errors.append(f"Expected export '{export}' not found in __init__.py")

    hatch_config = pyproject.get("tool", {}).get("hatch", {})
    build_targets = hatch_config.get("build", {}).get("targets", {})
    wheel_config = build_targets.get("wheel", {})
    packages = wheel_config.get("packages", [])
    if "src/posting" not in packages:
        errors.append(
            f"Package 'src/posting' not found in hatch build targets (found: {packages})"
        )

    if errors:
        return CheckResult(
            "package-entry",
            False,
            f"Found {len(errors)} package entry issue(s)",
            errors,
        )
    return CheckResult(
        "package-entry",
        True,
        "Package entry point, exports, and build config are consistent",
    )


def check_config_schema(baseline: BaselineConfig | None = None) -> CheckResult:
    """Check that config schema is valid and sample configs can be loaded."""
    from posting.config import Settings
    from posting.yaml import load, Loader

    sample_configs = list((TESTS_DIR / "sample-configs").glob("*.yaml"))
    errors: list[str] = []

    for config_file_path in sample_configs:
        try:
            with open(config_file_path, "r") as f:
                data = load(f, Loader=Loader) or {}
            Settings(**data)
        except Exception as e:
            rel_path = config_file_path.relative_to(ROOT)
            errors.append(f"{rel_path}: {e}")

    if errors:
        return CheckResult(
            "config-schema",
            False,
            f"Found {len(errors)} invalid config file(s)",
            errors,
        )
    return CheckResult(
        "config-schema",
        True,
        f"All {len(sample_configs)} sample config files validated successfully",
    )


def check_command_consistency(baseline: BaselineConfig | None = None) -> CheckResult:
    """Check that Makefile, pyproject.toml, and CI use consistent commands."""
    import tomllib

    errors: list[str] = []

    with open(ROOT / "pyproject.toml", "rb") as f:
        pyproject = tomllib.load(f)

    makefile = ROOT / "Makefile"
    if not makefile.exists():
        return CheckResult(
            "command-consistency",
            False,
            "Makefile not found",
        )

    makefile_content = makefile.read_text()

    make_targets = []
    for line in makefile_content.splitlines():
        if line.startswith(".PHONY:"):
            targets = line.replace(".PHONY:", "").strip().split()
            make_targets.extend(targets)

    expected_targets = ["test", "check", "check-baseline", "check-strict", "check-update-baseline", "check-list"]
    for target in expected_targets:
        if target not in make_targets:
            errors.append(f"Expected make target '{target}' not found in Makefile")

    ci_dir = ROOT / ".github" / "workflows"
    if ci_dir.exists():
        for yml_file in ci_dir.glob("*.yml"):
            content = yml_file.read_text()
            if "make test" in content and "make check" not in content:
                errors.append(
                    f"CI workflow {yml_file.name} runs 'make test' but not 'make check'"
                )

    dep_groups = pyproject.get("dependency-groups", {})
    dev_deps = dep_groups.get("dev", [])
    dev_dep_names = []
    for dep in dev_deps:
        if isinstance(dep, str):
            dev_dep_names.append(dep.split(">=")[0].split("==")[0].lower())
        elif isinstance(dep, dict):
            pass

    expected_dev_deps = ["ruff"]
    for dep in expected_dev_deps:
        if dep not in dev_dep_names:
            errors.append(
                f"Expected dev dependency '{dep}' not found in dependency-groups.dev"
            )

    if errors:
        return CheckResult(
            "command-consistency",
            False,
            f"Found {len(errors)} command consistency issue(s)",
            errors,
        )
    return CheckResult(
        "command-consistency",
        True,
        "Makefile, pyproject.toml, and CI commands are consistent",
    )


CHECKS: dict[str, CheckFunction] = {
    "ruff": check_ruff,
    "type-check": check_type_check,
    "collection-schema": check_collection_schema,
    "collection-load": check_collection_load,
    "cli-help": check_cli_help,
    "package-entry": check_package_entry,
    "config-schema": check_config_schema,
    "command-consistency": check_command_consistency,
}

BASELINE_CHECKS = [
    "collection-schema",
    "collection-load",
    "cli-help",
    "package-entry",
    "config-schema",
    "command-consistency",
]

STRICT_CHECKS = [
    "ruff",
    "type-check",
]

DEFAULT_CHECKS = BASELINE_CHECKS + STRICT_CHECKS


def list_checks() -> None:
    print("Available checks:")
    print("\n  Baseline consistency (always run, block on failure):")
    for name in BASELINE_CHECKS:
        func = CHECKS[name]
        doc = func.__doc__ or "No description"
        print(f"    {name:<22} {doc.splitlines()[0]}")
    print("\n  Strict threshold checks (always run, block on NEW issues):")
    for name in STRICT_CHECKS:
        func = CHECKS[name]
        doc = func.__doc__ or "No description"
        print(f"    {name:<22} {doc.splitlines()[0]}")
    baseline = BaselineConfig.load()
    print(f"\nBaseline thresholds:")
    print(f"  ruff_errors:    {baseline.ruff_errors or 'not set'}")
    print(f"  type_errors:    {baseline.type_errors or 'not set'}")
    print(f"\nDefault checks: {', '.join(DEFAULT_CHECKS)}")
    print(
        "\nUsage examples:"
        "\n  make check                    # All checks, concise output (CI default)"
        "\n  make check-strict             # All checks, full verbose output"
        "\n  make check-update-baseline    # Update baseline thresholds"
        "\n  make check ARGS='collection-schema'  # Run specific checks"
        "\n  make check-list               # List all available checks"
    )


def update_baseline() -> bool:
    """Update baseline threshold counts for strict checks."""
    print(f"\n{'=' * 70}")
    print("Updating baseline thresholds...")
    print(f"{'=' * 70}")

    baseline = BaselineConfig()

    if run(["uv", "run", "ruff", "--version"]).returncode == 0:
        ruff_count, _ = count_ruff_errors()
        baseline.ruff_errors = ruff_count
        print(f"\n[ruff]    Current errors: {ruff_count} - saved as baseline")

    mypy_available = run(["uv", "run", "mypy", "--version"]).returncode == 0
    pyright_available = run(["uv", "run", "pyright", "--version"]).returncode == 0
    if mypy_available or pyright_available:
        type_count, _ = count_type_errors()
        if type_count >= 0:
            baseline.type_errors = type_count
            print(f"[type-check] Current errors: {type_count} - saved as baseline")

    try:
        baseline.save()
        print(f"\n✅ Baseline saved to {BASELINE_FILE.name}")
        print(
            "\nTip: Commit this file to git so CI can use it for regression checks."
        )
        return True
    except ImportError:
        print(
            "\n⚠️  tomli_w not installed - run: uv add --dev tomli_w"
        )
        return False
    except Exception as e:
        print(f"\n✗ Failed to save baseline: {e}")
        return False


def run_checks(check_names: list[str], verbose_strict: bool = False) -> bool:
    """Run the specified checks and return True if all passed.

    Args:
        check_names: List of check names to run.
        verbose_strict: If True, show full error details for strict checks.
    """
    results: list[CheckResult] = []

    for name in check_names:
        if name not in CHECKS:
            print(f"Error: Unknown check '{name}'")
            print(f"Use --list to see available checks.")
            return False

    baseline = BaselineConfig.load()
    has_strict_checks = any(n in STRICT_CHECKS for n in check_names)
    baseline_checks = [n for n in check_names if n in BASELINE_CHECKS]
    strict_checks = [n for n in check_names if n in STRICT_CHECKS]

    if has_strict_checks and (baseline.ruff_errors is None or baseline.type_errors is None):
        print(
            f"⚠️  Warning: No baseline set for strict checks. "
            f"Run --update-baseline first to establish thresholds."
        )

    if baseline_checks:
        print(f"\n{'=' * 70}")
        print(f"Baseline consistency checks (must pass): {', '.join(baseline_checks)}")
        print(f"{'=' * 70}")
        for name in baseline_checks:
            print(f"\n[{name}] Running...", end=" ", flush=True)
            try:
                result = CHECKS[name](None)
                results.append(result)
                if result.passed:
                    print(f"✓ {result.message}")
                else:
                    print(f"✗ {result.message}")
                    for detail in result.details:
                        print(f"    - {detail}")
            except Exception as e:
                results.append(CheckResult(name, False, f"Exception: {e}"))
                print(f"✗ Exception: {e}")

    if strict_checks:
        print(f"\n{'=' * 70}")
        print(
            f"Strict threshold checks (block on NEW issues): "
            f"{', '.join(strict_checks)}"
        )
        print(f"{'=' * 70}")
        for name in strict_checks:
            print(f"\n[{name}] Running...", end=" ", flush=True)
            try:
                result = CHECKS[name](baseline, verbose=verbose_strict)
                results.append(result)
                if result.passed:
                    print(f"✓ {result.message}")
                else:
                    print(f"✗ {result.message}")
                    for detail in result.details:
                        print(f"    - {detail}")
            except Exception as e:
                results.append(CheckResult(name, False, f"Exception: {e}"))
                print(f"✗ Exception: {e}")

    print(f"\n{'=' * 70}")
    passed = sum(1 for r in results if r.passed)
    total = len(results)
    print(f"Results: {passed}/{total} checks passed")

    baseline_failed = [r for r in results if r.name in BASELINE_CHECKS and not r.passed]
    strict_failed = [r for r in results if r.name in STRICT_CHECKS and not r.passed]

    if baseline_failed:
        print("\nFailed baseline checks:")
        for r in baseline_failed:
            print(f"  ✗ {r.name}: {r.message}")
        print(
            "\n⚠️  Release blocked - baseline checks must pass before publishing."
        )
        return False

    if strict_failed:
        print("\nFailed strict checks:")
        for r in strict_failed:
            print(f"  ✗ {r.name}: {r.message}")
        print(
            "\n⚠️  Release blocked - strict checks found NEW issues (regressions)."
        )
        return False

    if not baseline_failed and not strict_failed:
        print("\n✅ All checks passed! Ready for release.")
    elif not baseline_failed and strict_checks:
        print("\n✅ Baseline checks passed! (strict checks at or below baseline)")

    return True


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Posting development checks - layered project validation for release",
        epilog="Run without arguments for default checks (all checks, concise output).",
    )
    parser.add_argument(
        "checks",
        nargs="*",
        help="Names of checks to run (use --list to see available)",
    )
    parser.add_argument(
        "--baseline",
        action="store_true",
        help="Run all checks with concise output (default, CI mode)",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Run all checks with full verbose output for strict checks",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Same as --strict",
    )
    parser.add_argument(
        "--update-baseline",
        action="store_true",
        help="Update baseline threshold counts for strict checks",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List all available checks",
    )

    args = parser.parse_args()

    if args.list:
        list_checks()
        return 0

    if args.update_baseline:
        success = update_baseline()
        return 0 if success else 1

    verbose_strict = args.strict or args.all

    if args.checks:
        checks_to_run = args.checks
    else:
        checks_to_run = DEFAULT_CHECKS

    success = run_checks(checks_to_run, verbose_strict=verbose_strict)
    return 0 if success else 1


if __name__ == "__main__":
    sys.exit(main())

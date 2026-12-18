import ast
import sys
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src"
FORBIDDEN = {"fastapi", "sqlalchemy", "pydantic", "httpx", "torch"}


def imported_modules(path):
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                module = f"{node.module}.{alias.name}" if node.module else alias.name
                yield node.lineno, module


@pytest.mark.parametrize(
    ("context", "other"),
    [("moderation", "ml_lifecycle"), ("ml_lifecycle", "moderation")],
)
def test_domain_imports(context, other):
    domain = SRC / context / "domain"
    assert domain.is_dir()
    forbidden = FORBIDDEN | {other}
    violations = []
    for path in domain.rglob("*.py"):
        for line, module in imported_modules(path):
            root = module.removeprefix("src.").split(".", 1)[0]
            if root in forbidden:
                violations.append(f"{path.relative_to(SRC)}:{line} imports {module}")

    assert not violations, "\n".join(violations)


def test_ml_domain_uses_only_stdlib_and_its_own_modules():
    for path in (SRC / "ml_lifecycle/domain").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                if node.level:
                    # A relative import must stay inside the domain package.
                    assert node.level < len(
                        path.relative_to(SRC / "ml_lifecycle").parts
                    )
                    continue
                modules = [node.module]
            elif isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            else:
                continue
            for module in modules:
                assert (
                    module.split(".", 1)[0] in sys.stdlib_module_names
                    or module == "ml_lifecycle.domain"
                    or module.startswith("ml_lifecycle.domain.")
                ), f"{path}:{node.lineno} imports {module}"


def test_moderation_application_imports():
    application = SRC / "moderation" / "application"
    violations = [
        f"{path.relative_to(SRC)}:{line} imports {module}"
        for path in application.rglob("*.py")
        for line, module in imported_modules(path)
        if module.split(".", 1)[0] in {"fastapi", "sqlalchemy", "httpx"}
    ]
    assert not violations, "\n".join(violations)


def test_domains_only_import_shared_kernel():
    violations = []
    for context in ("moderation", "ml_lifecycle"):
        for path in (SRC / context / "domain").rglob("*.py"):
            for line, module in imported_modules(path):
                parts = module.removeprefix("src.").split(".")
                if parts[0] == "shared" and parts[1:2] != ["kernel"]:
                    violations.append(
                        f"{path.relative_to(SRC)}:{line} imports {module}"
                    )
    assert not violations, "\n".join(violations)


@pytest.mark.parametrize(
    ("context", "other"),
    [("moderation", "ml_lifecycle"), ("ml_lifecycle", "moderation")],
)
def test_contexts_do_not_import_each_other(context, other):
    violations = [
        f"{path.relative_to(SRC)}:{line} imports {module}"
        for path in (SRC / context).rglob("*.py")
        for line, module in imported_modules(path)
        if module.removeprefix("src.").split(".", 1)[0] == other
    ]
    assert not violations, "\n".join(violations)


def test_ml_does_not_reference_moderation_schema():
    violations = []
    for path in (SRC / "ml_lifecycle").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if node.value == "moderation" or "moderation." in node.value:
                    violations.append(f"{path.relative_to(SRC)}:{node.lineno}")
    assert not violations, "\n".join(violations)

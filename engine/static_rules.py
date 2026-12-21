import ast
import os
from pathlib import Path

from engine.models import Bug

SECRET_NAME_PARTS = ("password", "passwd", "secret", "api_key", "apikey", "token")
PLACEHOLDERS = {"changeme", "your-api-key"}


def _is_placeholder(value: str) -> bool:
    normalized = value.strip().casefold()
    return (
        not normalized
        or normalized in PLACEHOLDERS
        or (set(normalized) == {"x"})
        or (normalized.startswith("<") and normalized.endswith(">"))
    )


class _AssignmentVisitor(ast.NodeVisitor):
    def __init__(self, relative_path: str) -> None:
        self.relative_path = relative_path
        self.function_stack: list[str] = []
        self.bugs: list[Bug] = []

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self.function_stack.append(node.name)
        self.generic_visit(node)
        self.function_stack.pop()

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self.function_stack.append(node.name)
        self.generic_visit(node)
        self.function_stack.pop()

    def visit_Assign(self, node: ast.Assign) -> None:
        self._record(node.targets, node.value, node.lineno)
        self.generic_visit(node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        if node.value is not None:
            self._record([node.target], node.value, node.lineno)
        self.generic_visit(node)

    def _record(
        self,
        targets: list[ast.expr],
        value_node: ast.expr,
        line: int,
    ) -> None:
        if not isinstance(value_node, ast.Constant) or not isinstance(
            value_node.value, str
        ):
            return

        value = value_node.value
        if len(value) < 8 or _is_placeholder(value):
            return

        for target in targets:
            if not isinstance(target, ast.Name):
                continue
            name = target.id
            if not any(part in name.casefold() for part in SECRET_NAME_PARTS):
                continue

            self.bugs.append(
                Bug(
                    category="HardcodedSecret",
                    severity="high",
                    file=self.relative_path,
                    line=line,
                    function=self.function_stack[-1] if self.function_stack else "",
                    test_id="",
                    message=f"Hardcoded secret in {name}: {value[:4]}...",
                    status="detected",
                    root_cause=(
                        f"Hardcoded secret in {name}. Move it to an environment "
                        "variable (os.environ[...]) and rotate the key."
                    ),
                )
            )


def scan_static(project_dir: str) -> list[Bug]:
    root = Path(project_dir).resolve()
    if not root.is_dir():
        raise NotADirectoryError(root)

    bugs: list[Bug] = []

    for current_dir, directories, filenames in os.walk(root):
        directories[:] = sorted(
            name for name in directories if name not in {"tests", ".venv"}
        )
        for filename in sorted(filenames):
            if not filename.endswith(".py"):
                continue
            path = Path(current_dir) / filename
            relative_path = path.relative_to(root)
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=str(path))
            visitor = _AssignmentVisitor(relative_path.as_posix())
            visitor.visit(tree)
            bugs.extend(visitor.bugs)

    return bugs

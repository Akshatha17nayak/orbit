"""Small, inspectable Python repairs. Unknown behaviour is left to reviewers."""
import ast
from pathlib import Path
import re

from engine.fixer import FixProposal
from engine.policy import source


def propose_rule(bug, directory):
    if not source(directory, bug.file) or not bug.line:
        return None
    path = Path(bug.file)
    if "tests" in path.parts or path.name.startswith("test_") or path.name.endswith("_test.py"):
        return None
    try:
        text = (Path(directory) / path).read_text(encoding="utf-8")
        tree = ast.parse(text)
    except (SyntaxError, OSError, UnicodeError):
        return None
    for node in ast.walk(tree):
        if not isinstance(node, ast.Return) or node.lineno != bug.line:
            continue
        expr = node.value
        if not expr or node.end_lineno != bug.line:
            continue
        old = ast.get_source_segment(text, node)
        if not old or text.count(old) != 1:
            continue
        if bug.category == "IndexError" and isinstance(expr, ast.Subscript):
            if not isinstance(expr.value, ast.Name):
                continue
            name = expr.value.id
            if ast.unparse(expr) != f"{name}[len({name})]":
                continue
            if bug.function not in {"last", "last_item", "get_last", "last_element"}:
                continue
            return FixProposal("The sequence length is one beyond the last valid index.",
                               "medium", 1.0, [dict(file=bug.file, old=old, new=f"return {name}[-1]")],
                               "Rule PY001. Check the intended behaviour for empty sequences.")
        if bug.category == "NameError" and isinstance(expr, ast.Call) and isinstance(expr.func, ast.Attribute):
            owner = expr.func.value
            if not isinstance(owner, ast.Name) or owner.id not in {"math", "json", "statistics"}:
                continue
            module = owner.id
            if not re.search(rf"name '{module}' is not defined", bug.message + bug.trace):
                continue
            if any((Path(directory) / p).exists() for p in (module, module + ".py")):
                continue
            if any(isinstance(n, (ast.Import, ast.ImportFrom)) and
                   any((a.asname or a.name) == module for a in n.names) for n in ast.walk(tree)):
                continue
            indent = text.splitlines()[node.lineno - 1][:node.col_offset]
            if indent.strip() or not indent:
                continue
            return FixProposal(f"The function references {module} without importing it.",
                               "medium", 1.0, [dict(file=bug.file, old=old, new=f"import {module}\n{indent}{old}")],
                               "Rule PY002. Review the local standard library import.")
    return None

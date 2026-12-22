"""Deterministic repairs for an explicitly identified browser failure."""
from pathlib import Path
import re

from engine.fixer import FixProposal
from engine.policy import frontend_source

DOM = {"getElementByID": "getElementById", "queryselector": "querySelector",
       "querySelectorall": "querySelectorAll", "getElementsByClassname": "getElementsByClassName"}
EVENTS = {"onclick": "onClick", "onchange": "onChange", "onsubmit": "onSubmit",
          "onkeydown": "onKeyDown", "onkeyup": "onKeyUp", "oninput": "onInput"}


def _changes(root):
    stack = [root]
    while stack:
        node = stack.pop()
        stack.extend(node.named_children)
        if node.type == "call_expression":
            fn = node.child_by_field_name("function")
            if not fn or fn.type != "member_expression":
                continue
            obj, prop = fn.child_by_field_name("object"), fn.child_by_field_name("property")
            if obj and prop and obj.text == b"document" and prop.text.decode() in DOM:
                yield prop, DOM[prop.text.decode()], "JS001", "DOM method"
        elif node.type == "jsx_attribute" and len(node.named_children) == 2:
            key, value = node.named_children
            name = key.text.decode()
            tag = node.parent.child_by_field_name("name")
            if (name not in EVENTS or value.type != "jsx_expression" or not tag
                    or not re.fullmatch(rb"[a-z][a-z0-9]*", tag.text)):
                continue
            existing = [a.named_children[0].text.decode() for a in node.parent.named_children
                        if a.type == "jsx_attribute" and a.named_children]
            if EVENTS[name] not in existing and not any(a.type == "jsx_expression" for a in node.parent.named_children):
                yield key, EVENTS[name], "JSX001", "React event handler"


def propose_browser_fix(bug, directory):
    if not frontend_source(bug.file):
        return None
    path = Path(directory) / bug.file
    if not path.resolve().is_relative_to(Path(directory).resolve()) or not path.is_file() or path.stat().st_size > 256000:
        return None
    from tree_sitter import Language, Parser
    import tree_sitter_javascript
    parser = Parser(Language(tree_sitter_javascript.language()))
    data = path.read_bytes()
    try:
        text = data.decode()
    except UnicodeError:
        return None
    tree = parser.parse(data)
    if tree.root_node.has_error or not text.endswith("\n") or "\r" in text:
        return None
    changes = list(_changes(tree.root_node))
    if len(changes) != 1:
        return None
    node, replacement, rule, label = changes[0]
    row, col = node.start_point
    line = data.split(b"\n")[row]
    old = line.decode()
    if text.count(old) != 1:
        return None
    new = (line[:col] + replacement.encode() + line[node.end_point.column:]).decode()
    bug.line = row + 1
    return FixProposal(f"{label} {node.text.decode()} has incorrect casing.", "medium", 1.0,
                       [dict(file=bug.file, old=old, new=new)],
                       f"{rule} corrects the identifier to {replacement}. Review the browser behaviour before merging.")

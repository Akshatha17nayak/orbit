"""Map unified diff hunks to aligned lines for the reviewer."""
from itertools import zip_longest


def paired_lines(lines):
    before, after = [], []
    in_hunk = False
    for line in lines:
        if line.startswith("diff --git ") or line.startswith("--- a/"):
            in_hunk = False
        if in_hunk and line.startswith(("-", "+")):
            (before if line.startswith("-") else after).append(line)
            continue
        if before or after:
            yield from zip_longest(before, after, fillvalue="")
            before.clear()
            after.clear()
        if line.startswith("@@"):
            in_hunk = True
        if line.startswith("--- a/"):
            yield line, ""
        elif line.startswith("+++ b/"):
            yield "", line
        else:
            yield line, line
    yield from zip_longest(before, after, fillvalue="")

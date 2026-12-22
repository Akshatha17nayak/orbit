import re

REDACTED = "[REDACTED]"

_PRIVATE_KEY_RE = re.compile(
    r"-----BEGIN ([A-Z0-9 ]*PRIVATE KEY)-----.*?-----END \1-----",
    re.IGNORECASE | re.DOTALL,
)
_ASSIGNMENT_RE = re.compile(
    r"(?P<label>(?<![\w])[\w]*(?:password|passwd|secret|api_key|apikey|token)"
    r"\b\s*[:=]\s*)"
    r"(?P<value>\"[^\"\r\n]*\"|'[^'\r\n]*'|"
    r"[A-Za-z0-9_~+/-]+(?:\.[A-Za-z0-9_~+/-]+)*={0,2})"
    r"(?![\w./(\[])",
    re.IGNORECASE,
)
_PREFIX_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:sk_live_|sk-|github_pat_|gh[pousr]_|AKIA)[A-Za-z0-9_-]+"
)
_BEARER_RE = re.compile(
    r"(?i)(\bBearer\s+)([A-Za-z0-9._~+/-]+=*)"
)
_LONG_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9])"
    r"(?=[A-Za-z0-9]*[A-Za-z])"
    r"(?=[A-Za-z0-9]*[0-9])"
    r"[A-Za-z0-9]{32,}"
    r"(?![A-Za-z0-9])"
)


def _replace_assignment(match: re.Match[str]) -> str:
    value = match.group("value")
    if value.startswith(("'", '"')):
        quote = value[0]
        return f"{match.group('label')}{quote}{REDACTED}{quote}"
    return f"{match.group('label')}{REDACTED}"


def _is_path_component(text: str, start: int, end: int) -> bool:
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end)
    if line_end == -1:
        line_end = len(text)
    line = text[line_start:line_end]

    token_start = max(
        (line.rfind(char, 0, start - line_start) for char in " \t"),
        default=-1,
    ) + 1
    token_end_candidates = [
        position
        for char in " \t"
        if (position := line.find(char, end - line_start)) != -1
    ]
    token_end = min(token_end_candidates, default=len(line))
    token = line[token_start:token_end].strip("\"'()[]{}<>,;")
    return "/" in token or "\\" in token


def _replace_long_token(match: re.Match[str], text: str) -> str:
    if _is_path_component(text, match.start(), match.end()):
        return match.group(0)
    return REDACTED


def redact(text: str) -> str:
    text = _PRIVATE_KEY_RE.sub(REDACTED, text)
    text = _ASSIGNMENT_RE.sub(_replace_assignment, text)
    text = _PREFIX_RE.sub(REDACTED, text)
    text = _BEARER_RE.sub(lambda match: match.group(1) + REDACTED, text)
    return _LONG_TOKEN_RE.sub(lambda match: _replace_long_token(match, text), text)

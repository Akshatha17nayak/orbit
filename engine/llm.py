from contextvars import ContextVar
import hashlib
import json
import os
from pathlib import Path
from urllib import error, request

from dotenv import load_dotenv

if os.getenv("SECUREFIX_ENV", "local") == "local":
    load_dotenv("local.env")
    load_dotenv()

usage = ContextVar("usage", default=None)
CACHE_DIR = Path(".llm_cache")


class _Completion(str):
    """String-compatible response carrying replay-cache provenance."""

    def __new__(cls, content: str, from_cache: bool):
        value = super().__new__(cls, content)
        value.from_cache = from_cache
        return value

_DEFAULT_BASE_URLS = {
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
    "openrouter": "https://openrouter.ai/api/v1/chat/completions",
    "groq": "https://api.groq.com/openai/v1/chat/completions",
}


def _cache_key(system: str, user: str) -> str:
    payload = f"{system}\n{user}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _call_provider(system: str, user: str) -> str:
    api_key = os.environ.get("LLM_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("LLM_API_KEY is not set in local.env or environment.")

    provider = os.environ.get("LLM_PROVIDER", "gemini").strip().lower()
    configured_url = os.environ.get("LLM_BASE_URL", "").strip()
    base_url = (
        configured_url
        or _DEFAULT_BASE_URLS.get(provider, "")
    ).rstrip("/")
    if not base_url:
        raise RuntimeError(
            f"LLM_BASE_URL is required for provider '{provider}'."
        )

    default_model = "gemini-3.5-flash" if provider == "gemini" else ""
    model = os.environ.get("LLM_MODEL", default_model).strip()
    if not model:
        raise RuntimeError(
            "LLM_MODEL is required for this provider."
        )

    body = json.dumps(
        {
            "model": model,
            "temperature": 0,
            "max_tokens": 2000,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
    ).encode("utf-8")

    stats = usage.get()
    if stats is not None:
        if stats["calls"] >= int(os.getenv("SECUREFIX_CALL_LIMIT", "3")):
            raise RuntimeError("Per-scan provider call limit reached")
        stats["calls"] += 1
    req = request.Request(
        base_url,
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    try:
        with request.urlopen(req, timeout=45) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except error.HTTPError as exc:
        raise RuntimeError(f"LLM API HTTP {exc.code}") from exc
    except error.URLError as exc:
        raise RuntimeError(f"LLM API connection failed: {exc.reason}") from exc

    if stats is not None:
        tokens = data.get("usage") or {}
        for field in ("prompt_tokens", "completion_tokens"):
            stats[field] += int(tokens.get(field) or 0)
    choices = data.get("choices") or []
    if not choices:
        raise RuntimeError("LLM API returned no choices.")
    content = (choices[0].get("message") or {}).get("content", "")
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError("LLM API returned empty content.")
    return content


def complete(system: str, user: str) -> str:
    """Complete a prompt at temperature 0 with SHA-256 replay cache."""
    key = _cache_key(system, user)
    cache_path = CACHE_DIR / f"{key}.txt"
    cache_disabled = os.getenv("SECUREFIX_ENV", "local") != "local" or os.environ.get("LLM_CACHE", "").strip().lower() == "off"

    if not cache_disabled and cache_path.exists():
        return _Completion(cache_path.read_text(encoding="utf-8"), True)

    reply = _call_provider(system, user)
    if cache_disabled:
        return reply
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(reply, encoding="utf-8")
    return _Completion(reply, False)

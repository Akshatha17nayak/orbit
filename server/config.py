import os
import secrets
from urllib.parse import urlsplit

MODE = os.getenv("SECUREFIX_ENV", "local")
if MODE not in {"local", "production"}:
    raise RuntimeError("SECUREFIX_ENV must be local or production")
PRODUCTION = MODE == "production"
ORIGIN = os.getenv("SECUREFIX_ORIGIN", "").rstrip("/")
SECRET = os.getenv("SESSION_SECRET") or ("" if PRODUCTION else secrets.token_urlsafe(48))
if PRODUCTION:
    if len(SECRET) < 40 or SECRET.startswith("securefix-development"):
        raise RuntimeError("Set a private random SESSION_SECRET of at least 40 characters")
    if urlsplit(ORIGIN).scheme != "https" or not urlsplit(ORIGIN).hostname or urlsplit(ORIGIN).path:
        raise RuntimeError("SECUREFIX_ORIGIN must be an HTTPS origin")
    if not os.getenv("DATABASE_URL", "").startswith(("postgresql://", "postgresql+psycopg://")):
        raise RuntimeError("PostgreSQL is required in production")

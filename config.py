import os
from pathlib import Path
from dotenv import load_dotenv
from sqlalchemy.pool import NullPool

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _database_url():
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        if os.getenv("VERCEL"):
            raise RuntimeError("DATABASE_URL wajib diisi dengan connection string Supabase PostgreSQL.")
        return f"sqlite:///{BASE_DIR / 'instance' / 'dashboard_absa.db'}"
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+psycopg://", 1)
    elif url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    if url.startswith("postgresql+psycopg://"):
        if "sslmode=" not in url:
            url += "&sslmode=require" if "?" in url else "?sslmode=require"
    return url


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY")
    if not SECRET_KEY and not os.getenv("VERCEL"):
        SECRET_KEY = "local-development-only-change-me"
    if not SECRET_KEY:
        raise RuntimeError("SECRET_KEY wajib diatur pada Environment Variables Vercel.")

    SQLALCHEMY_DATABASE_URI = _database_url()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "poolclass": NullPool,
        "pool_pre_ping": True,
        "connect_args": {"prepare_threshold": None},
    } if SQLALCHEMY_DATABASE_URI.startswith("postgresql+psycopg://") else {}

    # Vercel limits request bodies; keep this below its 4.5 MB payload ceiling.
    MAX_CONTENT_LENGTH = int(os.getenv("MAX_CONTENT_LENGTH_MB", "4")) * 1024 * 1024
    UPLOAD_FOLDER = os.getenv("UPLOAD_FOLDER", "/tmp/dashboard_uploads")
    MODEL_FOLDER = str((BASE_DIR / os.getenv("MODEL_FOLDER", "models")).resolve())

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.getenv("COOKIE_SECURE", "true" if os.getenv("VERCEL") else "false").lower() == "true"
    PERMANENT_SESSION_LIFETIME = 60 * 60 * 8

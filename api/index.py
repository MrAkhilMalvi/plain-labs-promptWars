"""Vercel serverless ASGI entrypoint for PlainLabs."""

from app.main import app

__all__ = ["app"]

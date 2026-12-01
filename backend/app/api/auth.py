"""Minimal access control for a public demo deployment.

When OFFICER_ACCESS_TOKEN is set, every officer / admin / demo endpoint requires it, sent as the
`X-Officer-Token` header (or `?token=` for the browser's EventSource, which cannot send headers).
Citizen endpoints (intake, voice, tracking, confirm, dispute, catalog) stay open.
When it is unset (local development, tests), nothing is enforced.

This is a shared secret for a hackathon deployment, not real authentication: production needs
per-officer logins (SSO/OTP), roles per department, and actor identity taken from the session.
"""
import hmac

from fastapi import Header, HTTPException, Query

from app.config import settings


def require_officer(x_officer_token: str | None = Header(default=None),
                    token: str | None = Query(default=None, include_in_schema=False)) -> None:
    expected = settings.officer_access_token
    if not expected:
        return
    given = x_officer_token or token or ""
    if not hmac.compare_digest(given.encode(), expected.encode()):
        raise HTTPException(401, "Officer access token required (X-Officer-Token)")

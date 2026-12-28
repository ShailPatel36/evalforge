"""Browser sessions: an API key is given once, and the browser then holds a token that scripts cannot read."""

import hmac
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from evalforge.errors import Unauthorized
from evalforge.models import ApiKey, BrowserSession
from evalforge.projects import ALL_SCOPES, Principal, digest, find_key, is_admin_key
from evalforge.settings import get_settings

LIFETIME = timedelta(hours=12)


def create_session(db: Session, plain_key: str) -> tuple[str, Principal]:
    now = datetime.now(UTC)
    token = secrets.token_urlsafe(32)
    row = BrowserSession(token_hash=digest(token), expires_at=now + LIFETIME)
    if is_admin_key(plain_key):
        # Remembers which admin key was used, so changing that key ends the session.
        row.admin_digest = digest(plain_key)
        principal = Principal(None, ALL_SCOPES)
    else:
        key = find_key(db, plain_key)
        row.api_key_id = key.id
        principal = Principal(key.project_id, frozenset(key.scopes))
    db.execute(delete(BrowserSession).where(BrowserSession.expires_at <= now))
    db.add(row)
    db.flush()
    return token, principal


def principal_for_session(db: Session, token: str) -> Principal:
    found = db.execute(
        select(BrowserSession, ApiKey)
        .outerjoin(ApiKey, ApiKey.id == BrowserSession.api_key_id)
        .where(BrowserSession.token_hash == digest(token), BrowserSession.expires_at > datetime.now(UTC))
    ).one_or_none()
    if found is not None:
        session, key = found
        if key is not None and key.revoked_at is None:
            return Principal(key.project_id, frozenset(key.scopes))
        admin = get_settings().admin_key.get_secret_value()
        if session.admin_digest and admin and hmac.compare_digest(session.admin_digest, digest(admin)):
            return Principal(None, ALL_SCOPES)
    raise Unauthorized("Your session has ended. Sign in again")


def end_session(db: Session, token: str) -> None:
    db.execute(delete(BrowserSession).where(BrowserSession.token_hash == digest(token)))

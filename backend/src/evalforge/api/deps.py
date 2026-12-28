import uuid
from collections.abc import Callable, Iterator
from functools import lru_cache
from typing import Annotated

from fastapi import Cookie, Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from redis import Redis
from sqlalchemy.orm import Session

from evalforge.db import session_scope
from evalforge.errors import Forbidden, InvalidInput, NotFound, Unauthorized
from evalforge.projects import Principal, Scope, authenticate, get_project
from evalforge.runs.queue import RunQueue
from evalforge.sessions import principal_for_session
from evalforge.settings import get_settings


def get_db() -> Iterator[Session]:
    with session_scope() as db:
        yield db


# "function" scope commits before the reply is sent, so a client can always read back what it just wrote.
Db = Annotated[Session, Depends(get_db, scope="function")]
_bearer = HTTPBearer(auto_error=False)
SESSION_COOKIE = "evalforge_session"


def get_principal(
    db: Db,
    request: Request,
    token: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    session: Annotated[str | None, Cookie(alias=SESSION_COOKIE, include_in_schema=False)] = None,
    x_evalforge: Annotated[str | None, Header(include_in_schema=False)] = None,
) -> Principal:
    if token is not None:
        return authenticate(db, token.credentials)
    if session is None:
        raise Unauthorized("Send an API key as 'Authorization: Bearer <key>'")
    # Browsers send the cookie on their own, even for another local app's page. Only our own page can
    # add this header, because the API allows no cross-origin requests.
    if request.method != "GET" and x_evalforge != "dashboard":
        raise Forbidden("Changes made with a browser session need the header 'X-EvalForge: dashboard'")
    return principal_for_session(db, session)


Caller = Annotated[Principal, Depends(get_principal)]


def require_admin(caller: Caller) -> None:
    if caller.project_id is not None:
        raise Forbidden("Only the admin key can manage projects")


def project_with(scope: Scope) -> Callable[..., uuid.UUID]:
    """The project this request works in, once the key is known to allow `scope`."""

    def resolve(
        db: Db, caller: Caller, x_project_id: Annotated[uuid.UUID | None, Header()] = None
    ) -> uuid.UUID:
        if scope not in caller.scopes:
            raise Forbidden(f"This key does not have the '{scope}' scope")
        if caller.project_id is None:
            if x_project_id is None:
                raise InvalidInput("The admin key must name a project in X-Project-Id")
            return get_project(db, x_project_id).id
        if x_project_id not in (None, caller.project_id):
            raise NotFound("Project not found")
        return caller.project_id

    return resolve


Reader = Annotated[uuid.UUID, Depends(project_with("read"))]
Writer = Annotated[uuid.UUID, Depends(project_with("write"))]
Ingester = Annotated[uuid.UUID, Depends(project_with("ingest"))]


@lru_cache
def get_redis() -> Redis:
    return Redis.from_url(get_settings().redis_url, socket_connect_timeout=2, socket_timeout=5)


def get_queue() -> RunQueue:
    return RunQueue(get_redis())


Queue = Annotated[RunQueue, Depends(get_queue)]

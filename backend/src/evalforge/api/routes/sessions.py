from typing import Annotated

from fastapi import APIRouter, Cookie, Request, Response
from sqlalchemy.orm import Session

from evalforge.api.deps import SESSION_COOKIE, Caller, Db
from evalforge.api.schemas import ProjectOut, SessionIn, SessionOut
from evalforge.projects import Principal, get_project
from evalforge.sessions import LIFETIME, create_session, end_session

router = APIRouter(prefix="/session", tags=["session"])


def _describe(db: Session, who: Principal) -> SessionOut:
    project = ProjectOut.model_validate(get_project(db, who.project_id)) if who.project_id else None
    return SessionOut(admin=who.project_id is None, scopes=sorted(who.scopes), project=project)


@router.post("", status_code=201)
def sign_in(body: SessionIn, db: Db, request: Request, response: Response) -> SessionOut:
    token, who = create_session(db, body.key.get_secret_value())
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(LIFETIME.total_seconds()),
        path="/",
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https",
    )
    return _describe(db, who)


@router.get("")
def who_am_i(db: Db, caller: Caller) -> SessionOut:
    return _describe(db, caller)


@router.delete("", status_code=204)
def sign_out(
    db: Db,
    _: Caller,
    response: Response,
    token: Annotated[str | None, Cookie(alias=SESSION_COOKIE, include_in_schema=False)] = None,
) -> None:
    if token:
        end_session(db, token)
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, samesite="strict")

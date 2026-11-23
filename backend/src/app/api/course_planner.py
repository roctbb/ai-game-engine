"""Bounded read-only catalog for CodingProjects; execution data stays private."""
from __future__ import annotations

import base64
import hashlib
import json
from functools import lru_cache

import jwt
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, load_only

from competition.infrastructure.sqlalchemy_models import CompetitionOrm
from game_catalog.infrastructure.sqlalchemy_models import CatalogGameOrm
from identity.infrastructure.sqlalchemy_models import IdentitySessionOrm
from shared.config.settings import settings
from shared.db.session import create_sqlalchemy_engine


@lru_cache(maxsize=1)
def planner_engine():
    return create_sqlalchemy_engine()


def planner_db():
    with Session(planner_engine()) as session:
        yield session


def fail(status: int, code: str):
    raise HTTPException(status_code=status, detail={"code": code})


def planner_actor(
    authorization: str | None = Header(default=None), db: Session = Depends(planner_db)
) -> str:
    secret = settings.course_planner_secret
    if not secret:
        fail(503, "integration_not_configured")
    try:
        if not authorization or not authorization.startswith("Bearer "):
            raise ValueError("missing token")
        claims = jwt.decode(
            authorization[7:], secret, algorithms=["HS256"],
            audience="ai-code-battle", issuer="codingprojects",
            options={"require": ["sub", "iat", "exp", "purpose", "scope"]},
        )
        if (claims["purpose"] != "course-planner"
            or not {"catalog:read", "content:read"}.issubset(set(claims["scope"].split()))
            or type(claims["iat"]) is not int or type(claims["exp"]) is not int
            or not 0 < claims["exp"] - claims["iat"] <= 60
            or not claims["sub"].isdigit() or len(claims["sub"]) > 18):
            raise ValueError("invalid claims")
    except (jwt.PyJWTError, ValueError, TypeError, KeyError, AttributeError):
        fail(401, "integration_unauthorized")
    # Only a local GeekClass identity is authoritative; dev sessions cannot grant access.
    role = db.scalar(select(IdentitySessionOrm.role).where(
        IdentitySessionOrm.external_user_id == claims["sub"],
        IdentitySessionOrm.provider == "geekclass",
    ).order_by(IdentitySessionOrm.created_at.desc(), IdentitySessionOrm.session_id.desc()).limit(1))
    if role not in {"teacher", "admin"}:
        fail(403, "access_denied")
    return claims["sub"]


router = APIRouter(prefix="/integrations/course-planner/v1", tags=["course_planner"])
TYPES = {"task": "Задание", "game": "Командная игра", "competition": "Соревнование"}


@router.get("/manifest")
def manifest(_: str = Depends(planner_actor)):
    return {"protocol_version": "1", "provider_key": "ai-code-battle",
            "display_name": "Арена", "resource_types": [
                {"key": key, "label": label, "capabilities": {
                    "children": False, "components": False, "course_deadline": "planner"}}
                for key, label in TYPES.items()],
            "pagination": {"mode": "cursor", "default_limit": 25, "max_limit": 50},
            "search": {"server_side": True, "fields": ["title", "description"]}}


def query_for(kind: str):
    if kind == "competition":
        return select(CompetitionOrm).options(load_only(
            CompetitionOrm.competition_id, CompetitionOrm.title, CompetitionOrm.game_id,
            CompetitionOrm.status, CompetitionOrm.format, CompetitionOrm.updated_at,
        )), CompetitionOrm.competition_id, CompetitionOrm.title
    query = select(CatalogGameOrm).options(load_only(
        CatalogGameOrm.game_id, CatalogGameOrm.slug, CatalogGameOrm.title, CatalogGameOrm.mode,
        CatalogGameOrm.description, CatalogGameOrm.difficulty, CatalogGameOrm.topics,
        CatalogGameOrm.active_version_id,
    ))
    query = query.where(CatalogGameOrm.mode == "single_task" if kind == "task"
                        else CatalogGameOrm.mode != "single_task")
    return query, CatalogGameOrm.game_id, CatalogGameOrm.title


def card(kind: str, row):
    if kind == "competition":
        identity, description, state = row.competition_id, "", row.status
        metadata = {"game_id": row.game_id, "format": row.format}
        path = "/competitions/" + identity
        revision = str(row.updated_at)
    else:
        identity, description = row.game_id, (row.description or "")[:1000]
        state = "active" if row.active_version_id else "draft"
        metadata = {"difficulty": row.difficulty, "topics": row.topics or []}
        path = "/tasks/" + identity if kind == "task" else "/games/" + identity + "/docs"
        revision = str(row.active_version_id)
    public = {"external_id": identity, "type": kind, "type_label": TYPES[kind],
              "title": row.title[:500], "description": description,
              "open_url": settings.frontend_url.rstrip("/") + path,
              "source_state": state, "public_metadata": metadata}
    public["source_revision"] = hashlib.sha256(
        json.dumps([public, revision], sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return public


@router.get("/resources")
def resources(
    type: str = "", query: str = Query(default="", max_length=200),
    cursor: str | None = Query(default=None, max_length=4096),
    limit: int = Query(default=25, ge=1, le=50),
    actor: str = Depends(planner_actor), db: Session = Depends(planner_db),
):
    if type and type not in TYPES:
        fail(422, "invalid_filter")
    query = query.strip()
    signature = hashlib.sha256(json.dumps([actor, type, query]).encode()).hexdigest()
    after_type, after_id = "", ""
    if cursor:
        try:
            value = json.loads(base64.urlsafe_b64decode(cursor))
            after_type, after_id = value["type"], value["after"]
            if (value["signature"] != signature or after_type not in TYPES
                or type and after_type != type or not isinstance(after_id, str)
                or not 0 < len(after_id) <= 64):
                raise ValueError("invalid cursor")
        except (ValueError, KeyError, TypeError):
            fail(409, "cursor_expired")
    items = []
    for kind in [type] if type else sorted(TYPES):
        if kind < after_type:
            continue
        statement, identity, title = query_for(kind)
        if kind == after_type:
            statement = statement.where(identity > after_id)
        if query:
            escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            match = title.ilike("%" + escaped + "%", escape="\\")
            if kind != "competition":
                match = or_(match, CatalogGameOrm.description.ilike(
                    "%" + escaped + "%", escape="\\"))
            statement = statement.where(match)
        rows = db.scalars(statement.order_by(identity).limit(limit + 1 - len(items))).all()
        items.extend(card(kind, row) for row in rows)
        if len(items) > limit:
            break
    more, items = len(items) > limit, items[:limit]
    next_cursor = base64.urlsafe_b64encode(json.dumps({
        "signature": signature, "type": items[-1]["type"], "after": items[-1]["external_id"],
    }).encode()).decode() if more else None
    return {"protocol_version": "1", "provider_key": "ai-code-battle", "items": items,
            "page": {"has_more": more, "next_cursor": next_cursor, "total_count": None}}


@router.get("/resources/detail")
def detail(
    type: str, external_id: str = Query(max_length=64),
    _: str = Depends(planner_actor), db: Session = Depends(planner_db),
):
    if type not in TYPES:
        fail(404, "resource_not_found")
    statement, identity, _title = query_for(type)
    row = db.scalar(statement.where(identity == external_id).limit(1))
    if row is None:
        fail(404, "resource_not_found")
    return card(type, row)

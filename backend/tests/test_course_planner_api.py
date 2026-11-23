import time
from datetime import datetime, timezone

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.course_planner import planner_db, router
from competition.infrastructure.sqlalchemy_models import CompetitionOrm
from game_catalog.infrastructure.sqlalchemy_models import CatalogGameOrm
from identity.infrastructure.sqlalchemy_models import IdentitySessionOrm
from shared.config.settings import settings
from shared.db.base import Base

SECRET = "course-planner-test-secret-32-bytes-minimum"
ROOT = "/api/v1/integrations/course-planner/v1"


@pytest.fixture()
def planner_client(monkeypatch):
    monkeypatch.setattr(settings, "course_planner_secret", SECRET)
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(IdentitySessionOrm(session_id="teacher", external_user_id="666", nickname="Teacher",
                                 role="teacher", provider="geekclass", created_at=datetime.now(timezone.utc)))
        for i in range(7):
            db.add(CatalogGameOrm(game_id=f"game-{i}", slug=f"slug-{i}", title=f"Алгоритмы {i}",
                                 mode="single_task" if i < 5 else "multiplayer", description="Учебная игра",
                                 topics=["Циклы"], active_version_id="v1"))
        db.add(CompetitionOrm(competition_id="competition-1", game_id="game-6", game_version_id="v1",
                              title="Командный турнир", format="round_robin", tie_break_policy="score",
                              advancement_top_k=1, match_size=4, status="registration",
                              created_at=datetime.now(timezone.utc), updated_at=datetime.now(timezone.utc)))
        db.commit()
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    def session():
        with Session(engine) as db:
            yield db
    app.dependency_overrides[planner_db] = session
    with TestClient(app) as client:
        yield client, engine
    engine.dispose()


def headers(**overrides):
    claims = {"iss": "codingprojects", "aud": "ai-code-battle", "purpose": "course-planner",
              "sub": "666", "scope": "catalog:read content:read", "iat": int(time.time()),
              "exp": int(time.time()) + 60, **overrides}
    return {"Authorization": "Bearer " + jwt.encode(claims, SECRET, algorithm="HS256")}


def test_bounded_search_pages_details_and_no_execution_data(planner_client):
    client, engine = planner_client
    manifest = client.get(ROOT + "/manifest", headers=headers())
    assert manifest.status_code == 200
    assert {t["key"] for t in manifest.json()["resource_types"]} == {"task", "game", "competition"}
    page = client.get(ROOT + "/resources", params={"type": "task", "limit": 2}, headers=headers()).json()
    assert len(page["items"]) == 2 and page["page"]["has_more"]
    second = client.get(ROOT + "/resources", params={"type": "task", "limit": 2, "cursor": page["page"]["next_cursor"]}, headers=headers()).json()
    assert not set(i["external_id"] for i in page["items"]) & set(i["external_id"] for i in second["items"])
    assert client.get(ROOT + "/resources", params={"type": "game"}, headers=headers()).json()["items"][0]["type"] == "game"
    search = client.get(ROOT + "/resources", params={"type": "task", "query": "Алгоритмы 2"}, headers=headers())
    assert len(search.json()["items"]) == 1
    detail = client.get(ROOT + "/resources/detail", params={"type": "competition", "external_id": "competition-1"}, headers=headers()).json()
    assert detail["title"] == "Командный турнир"
    assert set(detail) <= {"external_id", "type", "type_label", "title", "description", "open_url", "source_state", "source_revision", "public_metadata"}
    assert "entrants_json" not in str(detail) and "rounds_json" not in str(detail)
    assert client.get(ROOT + "/resources", params={"limit": 51}, headers=headers()).status_code == 422
    assert client.get(ROOT + "/resources", params={"type": "game", "cursor": page["page"]["next_cursor"]}, headers=headers()).status_code == 409
    assert client.get(ROOT + "/resources", params={"query": "%"}, headers=headers()).json()["items"] == []
    with Session(engine) as db:
        assert len(db.scalars(select(CatalogGameOrm)).all()) == 7
        assert len(db.scalars(select(CompetitionOrm)).all()) == 1


@pytest.mark.parametrize("claims", [
    {"aud": "geekexam"}, {"iss": "other"}, {"purpose": "login"}, {"scope": "catalog:read"},
    {"exp": int(time.time()) - 1}, {"exp": int(time.time()) + 600}, {"sub": "student"},
])
def test_wrong_token_claims_are_rejected(planner_client, claims):
    client, _ = planner_client
    assert client.get(ROOT + "/manifest", headers=headers(**claims)).status_code == 401


def test_missing_secret_student_and_dev_session_do_not_grant_access(planner_client, monkeypatch):
    client, engine = planner_client
    assert client.get(ROOT + "/manifest").status_code == 401
    assert client.get(ROOT + "/manifest", headers=headers(sub="111")).status_code == 403
    with Session(engine) as db:
        identity = db.get(IdentitySessionOrm, "teacher")
        identity.role = "student"
        db.commit()
    assert client.get(ROOT + "/manifest", headers=headers()).status_code == 403
    with Session(engine) as db:
        identity = db.get(IdentitySessionOrm, "teacher")
        identity.role, identity.provider = "teacher", "dev"
        db.commit()
    assert client.get(ROOT + "/manifest", headers=headers()).status_code == 403
    monkeypatch.setattr(settings, "course_planner_secret", "")
    assert client.get(ROOT + "/manifest", headers=headers()).status_code == 503

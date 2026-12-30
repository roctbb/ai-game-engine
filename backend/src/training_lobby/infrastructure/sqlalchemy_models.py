from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Index, String, Text
from sqlalchemy import JSON as SqlJson
from sqlalchemy.orm import Mapped, mapped_column

from shared.db.base import Base


class LobbyPublicationOrm(Base):
    __tablename__ = "lobby_code_publications"
    __table_args__ = (
        Index("ix_lobby_publication_history", "lobby_id", "team_id", "subject", "slot", "character", "id"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    lobby_id: Mapped[str] = mapped_column(String(64))
    team_id: Mapped[str] = mapped_column(String(64))
    subject: Mapped[str] = mapped_column(String(280))
    slot: Mapped[str] = mapped_column(String(64))
    character: Mapped[str] = mapped_column(String(32))
    revision: Mapped[int]
    code: Mapped[str] = mapped_column(Text)
    origin: Mapped[str] = mapped_column(String(16))
    recorded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LobbyDraftOrm(Base):
    __tablename__ = "lobby_code_drafts"
    lobby_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    subject: Mapped[str] = mapped_column(String(280), primary_key=True)
    character: Mapped[str] = mapped_column(String(32), primary_key=True)
    slot_key: Mapped[str] = mapped_column(String(64), primary_key=True, server_default="")
    revision: Mapped[int]
    code: Mapped[str] = mapped_column(Text)


class LobbyOrm(Base):
    tutor_model: Mapped[str | None] = mapped_column(String(64), nullable=True)
    tutor_mode: Mapped[str | None] = mapped_column(String(16), nullable=True)
    roster_json: Mapped[dict | None] = mapped_column(SqlJson, nullable=True)
    __tablename__ = "training_lobbies"

    lobby_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    game_id: Mapped[str] = mapped_column(String(64), index=True)
    game_version_id: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(Text)

    kind: Mapped[str] = mapped_column(String(32), index=True)
    access: Mapped[str] = mapped_column(String(32), index=True)
    access_code: Mapped[str | None] = mapped_column(String(120), nullable=True)
    max_teams: Mapped[int]
    status: Mapped[str] = mapped_column(String(32), index=True)

    teams_json: Mapped[dict[str, dict[str, object]]] = mapped_column(SqlJson, default=dict)
    last_scheduled_run_ids_json: Mapped[list[str]] = mapped_column(SqlJson, default=list)
    last_scheduled_match_groups_json: Mapped[list[list[str]]] = mapped_column(SqlJson, default=list)
    auto_delete_training_runs_days: Mapped[int | None] = mapped_column(nullable=True)
    cumulative_stats_by_team_json: Mapped[dict[str, dict[str, object]]] = mapped_column(SqlJson, default=dict, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    guard_json: Mapped[dict] = mapped_column(SqlJson, default=dict)

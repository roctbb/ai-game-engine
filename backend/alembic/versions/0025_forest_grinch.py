"""Rename the forest role in live rosters, leaving recorded lineups and code intact."""

from alembic import op
import sqlalchemy as sa

revision = "0025_forest_grinch"
down_revision = "0024_closed_lineups"
branch_labels = depends_on = None


def _rename(old: str, new: str) -> None:
    db = op.get_bind()
    games = sa.table("catalog_games", sa.column("game_id"), sa.column("slug"))
    game_id = db.scalar(sa.select(games.c.game_id).where(games.c.slug == "enchanted_forest_v1"))
    if not game_id:
        return

    versions = sa.table(
        "catalog_game_versions", sa.column("version_id"), sa.column("game_id"), sa.column("team_play", sa.JSON)
    )
    for row in db.execute(sa.select(versions).where(versions.c.game_id == game_id)):
        config = row.team_play
        if not config:
            continue
        for role in config["character_types"]:
            if role["key"] == old:
                role["key"] = new
        config["demo_lineup"] = [new if key == old else key for key in config["demo_lineup"]]
        db.execute(versions.update().where(versions.c.version_id == row.version_id).values(team_play=config))

    lobbies = sa.table(
        "training_lobbies", sa.column("lobby_id"), sa.column("game_id"), sa.column("roster_json", sa.JSON)
    )
    for row in db.execute(sa.select(lobbies).where(lobbies.c.game_id == game_id)):
        roster = row.roster_json
        if not roster:
            continue
        for member in roster["members"].values():
            for position in (member, *member.get("positions", {}).values()):
                if position.get("character") == old:
                    position["character"] = new
        db.execute(lobbies.update().where(lobbies.c.lobby_id == row.lobby_id).values(roster_json=roster))

    drafts = sa.table("lobby_code_drafts", sa.column("lobby_id"), sa.column("character"))
    lobby_ids = sa.select(lobbies.c.lobby_id).where(lobbies.c.game_id == game_id)
    db.execute(drafts.update().where(drafts.c.lobby_id.in_(lobby_ids), drafts.c.character == old).values(character=new))

    # Snapshots, competition rules and replays belong to the game package that created them.
    teams = sa.table(
        "workspace_teams", sa.column("team_id"), sa.column("game_id"),
        sa.column("lineup", sa.JSON), sa.column("role_programs", sa.JSON),
    )
    for row in db.execute(sa.select(teams).where(teams.c.game_id == game_id)):
        changes = {}
        characters = (row.lineup or {}).get("characters", {})
        for slot, role in characters.items():
            if role == old:
                characters[slot] = new
                changes["lineup"] = row.lineup
        for programs in (row.role_programs or {}).values():
            if old in programs:
                if new in programs:
                    raise RuntimeError(f"Team {row.team_id} has programs under both role keys")
                programs[new] = programs.pop(old)
                changes["role_programs"] = row.role_programs
        if changes:
            db.execute(teams.update().where(teams.c.team_id == row.team_id).values(**changes))


def upgrade() -> None:
    _rename("snowman", "grinch")


def downgrade() -> None:
    _rename("grinch", "snowman")

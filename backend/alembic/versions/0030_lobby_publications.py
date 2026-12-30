"""Private publication history, independent of replay retention."""
import sqlalchemy as sa
from alembic import op

revision = "0030_lobby_publications"
down_revision = "0029_tutor_draft_mark"
branch_labels = depends_on = None


def upgrade():
    # A previous warm API may have created the empty ORM schema before Alembic.
    # Never seed over records or silently accept an incompatible table.
    db = op.get_bind()
    history = op.create_table(
        "lobby_code_publications",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("lobby_id", sa.String(64), nullable=False),
        sa.Column("team_id", sa.String(64), nullable=False),
        sa.Column("subject", sa.String(280), nullable=False),
        sa.Column("slot", sa.String(64), nullable=False),
        sa.Column("character", sa.String(32), nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("code", sa.Text, nullable=False),
        sa.Column("origin", sa.String(16), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True)),
        if_not_exists=True,
    )
    op.create_index("ix_lobby_publication_history", history.name,
                    ["lobby_id", "team_id", "subject", "slot", "character", "id"], if_not_exists=True)
    actual = sa.Table(history.name, sa.MetaData(), autoload_with=db)
    def signature(table):
        return {c.name: (c.type.compile(dialect=db.dialect), c.nullable, c.primary_key) for c in table.c}
    if signature(actual) != signature(history) or db.scalar(sa.select(actual.c.id).limit(1)) is not None:
        raise RuntimeError("Unexpected existing publication history")
    teams = sa.table("workspace_teams", sa.column("team_id"), sa.column("lobby_id"),
                     sa.column("lineup", sa.JSON), sa.column("slots_json", sa.JSON),
                     sa.column("role_programs", sa.JSON))
    lobbies = sa.table("training_lobbies", sa.column("lobby_id"))
    snaps = sa.table("workspace_team_snapshots", sa.column("team_id"), sa.column("lineup", sa.JSON),
                     sa.column("codes_by_slot_json", sa.JSON), sa.column("revisions_by_slot_json", sa.JSON),
                     sa.column("role_programs", sa.JSON), sa.column("created_at", sa.DateTime(timezone=True)))
    active = teams.join(lobbies, lobbies.c.lobby_id == teams.c.lobby_id)
    entries = {}

    def collect(lid, tid, lineup, programs, reserves, when=None):
        authors = (lineup or {}).get("authors", {})
        for slot, subject in authors.items():
            choices = dict((reserves or {}).get(slot, {}))
            if slot in programs:
                choices[lineup["characters"].get(slot)] = programs[slot]
            for role, value in choices.items():
                if not role or not subject or not value.get("revision") or not value.get("code"):
                    continue
                key = (lid, tid, subject, slot, role, value["revision"], value["code"])
                if when and key in entries:
                    continue
                # Put current versions last even if an older lineup reused a version number.
                prior = entries.pop(key, None)
                entries[key] = prior or dict(
                    lobby_id=lid, team_id=tid, subject=subject, slot=slot, character=role,
                    revision=value["revision"], code=value["code"],
                    origin="match" if when else "legacy", recorded_at=when,
                )

    query = sa.select(teams.c.lobby_id, snaps).select_from(
        active.join(snaps, snaps.c.team_id == teams.c.team_id)
    ).where(snaps.c.lineup["authors"].as_string().is_not(None)).order_by(snaps.c.created_at)
    for lid, tid, lineup, codes, revisions, reserves, when in db.execute(query):
        # Individual practice has only one authored slot. Staff practice can have several.
        authors = lineup.get("authors") or {}
        if (len(authors) < 2 or set(authors) != set(codes) or lineup.get("training_only")
                or lineup.get("name", "").endswith(" · проба")):
            continue
        collect(lid, tid, lineup, {s: dict(code=c, revision=revisions.get(s)) for s, c in codes.items()},
                reserves, when)
    for tid, lid, lineup, slots, reserves in db.execute(sa.select(teams).select_from(active)):
        collect(lid, tid, lineup, slots, reserves)
    if entries:
        db.execute(history.insert(), list(entries.values()))


def downgrade():
    op.drop_table("lobby_code_publications")

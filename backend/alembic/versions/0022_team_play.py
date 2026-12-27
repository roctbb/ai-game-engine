"""Shared lobby rosters and versioned character selection."""

from alembic import op
import sqlalchemy as sa

revision = "0022_team_play"
down_revision = "0021_lobby_fair_mode"
branch_labels = depends_on = None

columns = [
    ("catalog_game_versions", "team_play", sa.JSON()),
    ("workspace_teams", "lobby_id", sa.String(64)),
    ("workspace_teams", "lineup", sa.JSON()),
    ("workspace_team_snapshots", "lineup", sa.JSON()),
    ("training_lobbies", "roster_json", sa.JSON()),
]


def upgrade():
    for table, field, kind in columns:
        op.add_column(table, sa.Column(field, kind))
    op.create_table(
        "lobby_code_drafts",
        sa.Column("lobby_id", sa.String(64), primary_key=True),
        sa.Column("subject", sa.String(280), primary_key=True),
        sa.Column("character", sa.String(32), primary_key=True),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
    )


def downgrade():
    op.drop_table("lobby_code_drafts")
    for table, field, _ in reversed(columns):
        op.drop_column(table, field)

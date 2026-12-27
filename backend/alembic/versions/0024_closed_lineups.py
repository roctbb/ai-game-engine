"""Keep role publications and frozen selection rules separate from public lineups."""

from alembic import op
import sqlalchemy as sa

revision = "0024_closed_lineups"
down_revision = "0023_draft_slots"
branch_labels = None
depends_on = None

COLUMNS = (
    ("workspace_teams", "role_programs"),
    ("workspace_team_snapshots", "role_programs"),
    ("competitions", "lineup_rules"),
)


def upgrade():
    for table, field in COLUMNS:
        op.add_column(table, sa.Column(field, sa.JSON(), nullable=True))


def downgrade():
    for table, field in reversed(COLUMNS):
        op.drop_column(table, field)

"""Persist classroom admission and network events alongside each lobby."""
from alembic import op
import sqlalchemy as sa

revision = "0021_lobby_fair_mode"
down_revision = "0020_remote_workers"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("training_lobbies", sa.Column("guard_json", sa.JSON(), nullable=False, server_default="{}"))


def downgrade():
    op.drop_column("training_lobbies", "guard_json")

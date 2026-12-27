"""Allow the teacher to choose the answer model per lobby."""

import sqlalchemy as sa
from alembic import op

revision = "0028_lobby_tutor_model"
down_revision = "0027_arena_tutor_jobs"
branch_labels = depends_on = None


def upgrade():
    op.add_column("training_lobbies", sa.Column("tutor_model", sa.String(64), nullable=True))


def downgrade():
    op.drop_column("training_lobbies", "tutor_model")

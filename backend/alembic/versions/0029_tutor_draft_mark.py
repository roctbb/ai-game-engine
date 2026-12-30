"""Keep a private draft comparison mark separate from the public transcript."""

import sqlalchemy as sa

from alembic import op

revision = "0029_tutor_draft_mark"
down_revision = "0028_lobby_tutor_model"
branch_labels = depends_on = None


def upgrade():
    op.add_column("arena_tutor_turns", sa.Column("draft_mark", sa.JSON, nullable=True))


def downgrade():
    op.drop_column("arena_tutor_turns", "draft_mark")

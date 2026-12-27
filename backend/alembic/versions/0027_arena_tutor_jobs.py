"""One pending or failed question per student. No code or replay payloads."""

import sqlalchemy as sa
from alembic import op

revision = "0027_arena_tutor_jobs"
down_revision = "0026_arena_tutor"
branch_labels = depends_on = None
depends_on = None


def upgrade():
    op.create_table(
        "arena_tutor_jobs",
        sa.Column("subject", sa.String(280), primary_key=True),
        sa.Column("request_id", sa.String(36), nullable=False),
        sa.Column("started", sa.Float(), nullable=False),
        sa.Column("data", sa.JSON, nullable=False),
    )


def downgrade():
    op.drop_table("arena_tutor_jobs")

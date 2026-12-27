"""Arena tutor permissions and conversations. Never store source or replay data."""

from alembic import op
import sqlalchemy as sa

revision = "0026_arena_tutor"
down_revision = "0025_forest_grinch"
branch_labels = depends_on = None


def upgrade():
    op.add_column("training_lobbies", sa.Column("tutor_mode", sa.String(16), nullable=True))
    op.create_table(
        "arena_tutor_turns",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("subject", sa.String(280), nullable=False),
        sa.Column("game_id", sa.String(64), nullable=False),
        sa.Column("lobby_id", sa.String(64)),
        sa.Column("data", sa.JSON, nullable=False),
    )
    op.create_index("tutor_student_game", "arena_tutor_turns", ["subject", "game_id", "id"])
    op.create_index("tutor_lobby", "arena_tutor_turns", ["lobby_id", "id"])


def downgrade():
    op.drop_table("arena_tutor_turns")
    op.drop_column("training_lobbies", "tutor_mode")

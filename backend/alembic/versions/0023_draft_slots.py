"""Keep a separate draft for each independently controlled training position."""

from alembic import op
import sqlalchemy as sa

revision = "0023_draft_slots"
down_revision = "0022_team_play"
branch_labels = None
depends_on = None

TABLE = "lobby_code_drafts"
BASE_KEY = ("lobby_id", "subject", "character")
KEY = "lobby_code_drafts_pkey"


def upgrade():
    # The name convention gives SQLite's anonymous primary key a name during reflection.
    with op.batch_alter_table(TABLE, naming_convention={"pk": KEY}) as batch:
        batch.add_column(sa.Column("slot_key", sa.String(64), nullable=False, server_default=""))
        batch.drop_constraint(KEY, type_="primary")
        batch.create_primary_key(KEY, [*BASE_KEY, "slot_key"])


def downgrade():
    # The old schema only supports individual players' drafts.
    op.execute(sa.text("DELETE FROM lobby_code_drafts WHERE slot_key <> ''"))
    with op.batch_alter_table(TABLE, naming_convention={"pk": KEY}) as batch:
        batch.drop_constraint(KEY, type_="primary")
        batch.drop_column("slot_key")
        batch.create_primary_key(KEY, list(BASE_KEY))

"""Cache public domain icons separately from mailbox contact photos."""

import sqlalchemy as sa
from alembic import op

revision = "d526bf5a1c34"
down_revision = "a4166cde1a54"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "sender_icons",
        sa.Column("domain", sa.String(), primary_key=True),
        sa.Column("data", sa.LargeBinary()),
        sa.Column("refresh_at", sa.Integer(), nullable=False),
    )


def downgrade():
    op.drop_table("sender_icons")

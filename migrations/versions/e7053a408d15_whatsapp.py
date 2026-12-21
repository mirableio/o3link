"""Local WhatsApp organization and project categories."""

import sqlalchemy as sa
from alembic import op

revision = "e7053a408d15"
down_revision = "d526bf5a1c34"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("projects", sa.Column("category", sa.String(), nullable=False, server_default="Work"))
    op.create_table(
        "whatsapp_chats",
        sa.Column("store", sa.String(), primary_key=True),
        sa.Column("jid", sa.String(), primary_key=True),
        sa.Column("project_id", sa.String(), sa.ForeignKey("projects.id")),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("notes", sa.String(), nullable=False),
    )
    op.create_table(
        "whatsapp_stars",
        sa.Column("store", sa.String(), primary_key=True),
        sa.Column("jid", sa.String(), primary_key=True),
        sa.Column("mid", sa.String(), primary_key=True),
        sa.Column("created_at", sa.Integer()),
    )


def downgrade():
    op.drop_table("whatsapp_stars")
    op.drop_table("whatsapp_chats")
    op.drop_column("projects", "category")

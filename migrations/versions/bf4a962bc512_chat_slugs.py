"""Give existing WhatsApp chats stable short URLs."""

import sqlalchemy as sa
from alembic import op

from backend.slugs import mail_slug

revision = "bf4a962bc512"
down_revision = "e7053a408d15"
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    op.add_column("whatsapp_chats", sa.Column("slug", sa.String(), nullable=False, server_default=""))
    used = set()
    for store, jid in conn.exec_driver_sql("SELECT store, jid FROM whatsapp_chats").all():
        slug = mail_slug()
        while slug in used:
            slug = mail_slug()
        used.add(slug)
        conn.exec_driver_sql(
            "UPDATE whatsapp_chats SET slug=? WHERE store=? AND jid=?", (slug, store, jid)
        )
    op.create_index("ix_whatsapp_chats_slug", "whatsapp_chats", ["slug"], unique=True)


def downgrade():
    op.drop_index("ix_whatsapp_chats_slug", table_name="whatsapp_chats")
    op.drop_column("whatsapp_chats", "slug")

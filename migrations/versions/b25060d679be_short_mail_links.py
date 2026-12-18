"""Give conversations and messages short URL identifiers."""

import sqlalchemy as sa
from alembic import op

from backend.slugs import mail_slug

revision = "b25060d679be"
down_revision = "1785b59a343b"
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    for table in ("conversations", "gmail_messages"):
        op.add_column(table, sa.Column("slug", sa.String(), nullable=False, server_default=""))
        used = set()
        for key in conn.exec_driver_sql(f"SELECT id FROM {table}").scalars().all():
            slug = mail_slug()
            while slug in used:
                slug = mail_slug()
            used.add(slug)
            conn.exec_driver_sql(f"UPDATE {table} SET slug = ? WHERE id = ?", (slug, key))
        op.create_index(f"ix_{table}_slug", table, ["slug"], unique=True)


def downgrade():
    for table in ("gmail_messages", "conversations"):
        op.drop_index(f"ix_{table}_slug", table_name=table)
        op.drop_column(table, "slug")

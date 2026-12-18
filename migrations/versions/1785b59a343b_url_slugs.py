"""Add stable URL slugs without rebuilding tables referenced by foreign keys."""

import sqlalchemy as sa
from alembic import op

from backend.slugs import unique_slug

revision = "1785b59a343b"
down_revision = "9cd34dfaf10b"
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    projects = {}
    for table in ("projects", "tracks"):
        op.add_column(table, sa.Column("slug", sa.String(), nullable=False, server_default=""))
        used = set()
        rows = conn.exec_driver_sql(f"SELECT * FROM {table} ORDER BY created_at, id").mappings().all()
        for row in rows:
            prefix = projects[row["project_id"]] + "-" if table == "tracks" else ""
            slug = unique_slug(row["name"], used, prefix)
            used.add(slug)
            if table == "projects":
                projects[row["id"]] = slug
            conn.exec_driver_sql(f"UPDATE {table} SET slug = ? WHERE id = ?", (slug, row["id"]))
        op.create_index(f"ix_{table}_slug", table, ["slug"], unique=True)


def downgrade():
    for table in ("tracks", "projects"):
        op.drop_index(f"ix_{table}_slug", table_name=table)
        op.drop_column(table, "slug")

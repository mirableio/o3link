"""Separate temporary Gmail hits from workspace records and add calendar hints."""

from alembic import op
import sqlalchemy as sa

revision = "b4d2bfcc6810"
down_revision = "850fd4af144c"
branch_labels = None
depends_on = None


def upgrade():
    for name in ("search_cached_at", "workspace_until"):
        op.add_column("gmail_threads", sa.Column(name, sa.Integer()))
    op.add_column("gmail_threads", sa.Column("calendar_hint", sa.Boolean()))
    # Older databases have no search provenance. Keep those records.
    op.execute(
        "UPDATE gmail_threads SET workspace_until=last_sent_at+2592000000 WHERE in_inbox=0 AND coalesce(snoozed,0)=0 AND last_sent_at >= (unixepoch()-2592000)*1000"
    )


def downgrade():
    for name in ("calendar_hint", "workspace_until", "search_cached_at"):
        op.drop_column("gmail_threads", name)

"""Store project emoji and reconcile replies already synced from Gmail."""

import sqlalchemy as sa
from alembic import op

revision = "a4166cde1a54"
down_revision = "b25060d679be"
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    for name, icon in {
        "sparkles": "💫",
        "lock": "🔒",
        "graduation": "🎓",
        "battery": "🔋",
        "folder": "📁",
        "plus": "➕",
        "": "📁",
    }.items():
        conn.execute(
            sa.text("UPDATE projects SET icon=:icon WHERE icon=:name"), dict(icon=icon, name=name)
        )
    op.execute("""
        UPDATE conversations SET reply_later_since = NULL
        WHERE reply_later_since IS NOT NULL AND EXISTS (
            SELECT 1 FROM gmail_threads t JOIN gmail_messages m ON m.thread_id = t.id
            WHERE t.conversation_id = conversations.id AND NOT m.gone
              AND m.internal_date > conversations.reply_later_since AND m.in_reply_to != ''
              AND 'SENT' IN (SELECT value FROM json_each(m.labels))
              AND NOT EXISTS (SELECT 1 FROM json_each(m.labels) WHERE value IN ('DRAFT','TRASH','SPAM'))
        )
    """)


def downgrade():
    # User-editable data cannot be reliably reversed.
    pass

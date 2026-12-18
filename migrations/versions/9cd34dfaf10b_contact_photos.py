"""Optional read-only Google contact photos, scoped to a mailbox."""

from alembic import op
import sqlalchemy as sa

revision = "9cd34dfaf10b"
down_revision = "b4d2bfcc6810"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("gmail_accounts", sa.Column("photos_synced_at", sa.Integer()))
    op.create_table(
        "contact_photos",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("account_id", sa.String(), sa.ForeignKey("gmail_accounts.id"), nullable=False),
        sa.Column("email", sa.String(), nullable=False),
        sa.Column("url", sa.String(), nullable=False),
        sa.Column("mime", sa.String()),
        sa.Column("data", sa.LargeBinary()),
        sa.UniqueConstraint("account_id", "email"),
    )


def downgrade():
    op.drop_table("contact_photos")
    op.drop_column("gmail_accounts", "photos_synced_at")

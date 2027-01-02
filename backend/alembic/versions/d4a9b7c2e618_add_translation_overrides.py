"""Hausa wording chosen by reviewers

Revision ID: d4a9b7c2e618
Revises: c3e8a1f5d702
Create Date: 2027-01-02 09:00:00
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "d4a9b7c2e618"
down_revision = "c3e8a1f5d702"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "translation_overrides",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("english", sa.String(length=800), nullable=False),
        sa.Column("hausa", sa.String(length=1200), nullable=False),
        sa.Column("reviewed", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("updated_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_translation_overrides_english", "translation_overrides", ["english"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_translation_overrides_english", table_name="translation_overrides")
    op.drop_table("translation_overrides")

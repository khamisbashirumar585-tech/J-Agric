"""record which privacy notice each person accepted

Revision ID: b9d5f2a38c41
Revises: a8c4e1d07b32
Create Date: 2026-12-28 15:00:00
"""
from alembic import op
import sqlalchemy as sa

revision = "b9d5f2a38c41"
down_revision = "a8c4e1d07b32"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("privacy_accepted_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("privacy_version", sa.String(length=20), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "privacy_version")
    op.drop_column("users", "privacy_accepted_at")

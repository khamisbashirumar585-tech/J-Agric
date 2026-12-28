"""add rounded location to crop cases

Revision ID: a8c4e1d07b32
Revises: f7b3d2a96c15
Create Date: 2026-12-28 14:00:00
"""
from alembic import op
import sqlalchemy as sa

revision = "a8c4e1d07b32"
down_revision = "f7b3d2a96c15"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("crop_cases", sa.Column("latitude", sa.Float(), nullable=True))
    op.add_column("crop_cases", sa.Column("longitude", sa.Float(), nullable=True))


def downgrade() -> None:
    op.drop_column("crop_cases", "longitude")
    op.drop_column("crop_cases", "latitude")

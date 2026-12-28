"""add the farmer's last shared location

Revision ID: f7b3d2a96c15
Revises: e5a1c7d93b40
Create Date: 2026-12-27 18:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'f7b3d2a96c15'
down_revision: Union[str, None] = 'e5a1c7d93b40'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Nullable, so farmers who registered before this change keep working until the app asks them for it.
    op.add_column('farmer_profiles', sa.Column('latitude', sa.Float(), nullable=True))
    op.add_column('farmer_profiles', sa.Column('longitude', sa.Float(), nullable=True))
    op.add_column('farmer_profiles', sa.Column('location_accuracy_m', sa.Float(), nullable=True))
    op.add_column('farmer_profiles', sa.Column('location_updated_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column('farmer_profiles', 'location_updated_at')
    op.drop_column('farmer_profiles', 'location_accuracy_m')
    op.drop_column('farmer_profiles', 'longitude')
    op.drop_column('farmer_profiles', 'latitude')

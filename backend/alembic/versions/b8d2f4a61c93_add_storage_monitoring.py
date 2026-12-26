"""add storage monitoring

Revision ID: b8d2f4a61c93
Revises: a7c3e91f5b20
Create Date: 2026-12-24 20:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'b8d2f4a61c93'
down_revision: Union[str, None] = 'a7c3e91f5b20'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'storage_units',
        sa.Column('user_id', sa.UUID(), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('crop_key', sa.String(length=40), nullable=False),
        sa.Column('quantity_kg', sa.Integer(), nullable=False),
        sa.Column('storage_type', sa.String(length=60), nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('device_key_hash', sa.String(length=64), nullable=True),
        sa.Column('last_status', sa.String(length=20), nullable=False),
        sa.Column('last_reading_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_storage_units_user_id', 'storage_units', ['user_id'], unique=False)
    op.create_index('ix_storage_units_device_key_hash', 'storage_units', ['device_key_hash'], unique=True)
    op.create_table(
        'storage_readings',
        sa.Column('unit_id', sa.UUID(), nullable=False),
        sa.Column('temperature_c', sa.Float(), nullable=True),
        sa.Column('humidity_pct', sa.Float(), nullable=True),
        sa.Column('grain_moisture_pct', sa.Float(), nullable=True),
        sa.Column('source', sa.String(length=20), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.ForeignKeyConstraint(['unit_id'], ['storage_units.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_storage_readings_unit_id', 'storage_readings', ['unit_id'], unique=False)
    op.create_index('ix_storage_readings_unit_created', 'storage_readings', ['unit_id', 'created_at'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_storage_readings_unit_created', table_name='storage_readings')
    op.drop_index('ix_storage_readings_unit_id', table_name='storage_readings')
    op.drop_table('storage_readings')
    op.drop_index('ix_storage_units_device_key_hash', table_name='storage_units')
    op.drop_index('ix_storage_units_user_id', table_name='storage_units')
    op.drop_table('storage_units')

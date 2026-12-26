"""add farm records, market prices, outbreak alerts, visits, feedback and input requests

Revision ID: c9e1a5d72f48
Revises: b8d2f4a61c93
Create Date: 2026-12-25 09:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c9e1a5d72f48'
down_revision: Union[str, None] = 'b8d2f4a61c93'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TS = sa.text('(CURRENT_TIMESTAMP)')


def _base() -> list[sa.Column]:
    return [
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=TS, nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=TS, nullable=False),
        sa.PrimaryKeyConstraint('id'),
    ]


def upgrade() -> None:
    op.create_table(
        'farm_fields',
        sa.Column('user_id', sa.UUID(), nullable=False),
        sa.Column('name', sa.String(120), nullable=False),
        sa.Column('crop_key', sa.String(40), nullable=False),
        sa.Column('area_ha', sa.Float(), nullable=False),
        sa.Column('season', sa.String(40), nullable=False),
        sa.Column('planted_on', sa.Date(), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        *_base(),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
    )
    op.create_index('ix_farm_fields_user_id', 'farm_fields', ['user_id'])

    op.create_table(
        'farm_entries',
        sa.Column('field_id', sa.UUID(), nullable=False),
        sa.Column('user_id', sa.UUID(), nullable=False),
        sa.Column('kind', sa.String(20), nullable=False),
        sa.Column('category', sa.String(40), nullable=True),
        sa.Column('amount_naira', sa.Integer(), nullable=True),
        sa.Column('quantity_kg', sa.Integer(), nullable=True),
        sa.Column('entry_date', sa.Date(), nullable=False),
        sa.Column('note', sa.String(300), nullable=True),
        *_base(),
        sa.ForeignKeyConstraint(['field_id'], ['farm_fields.id']),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
    )
    op.create_index('ix_farm_entries_field_id', 'farm_entries', ['field_id'])
    op.create_index('ix_farm_entries_user_id', 'farm_entries', ['user_id'])

    op.create_table(
        'market_prices',
        sa.Column('user_id', sa.UUID(), nullable=False),
        sa.Column('lga_id', sa.UUID(), nullable=False),
        sa.Column('market_name', sa.String(100), nullable=False),
        sa.Column('crop_key', sa.String(40), nullable=False),
        sa.Column('price_per_kg', sa.Float(), nullable=False),
        sa.Column('reported_on', sa.Date(), nullable=False),
        *_base(),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.ForeignKeyConstraint(['lga_id'], ['local_government_areas.id']),
    )
    op.create_index('ix_market_prices_user_id', 'market_prices', ['user_id'])
    op.create_index('ix_market_prices_lga_id', 'market_prices', ['lga_id'])
    op.create_index('ix_market_prices_crop_key', 'market_prices', ['crop_key'])
    op.create_index('ix_market_prices_crop_date', 'market_prices', ['crop_key', 'reported_on'])

    op.create_table(
        'crop_cases',
        sa.Column('user_id', sa.UUID(), nullable=False),
        sa.Column('lga_id', sa.UUID(), nullable=False),
        sa.Column('crop_text', sa.String(100), nullable=False),
        sa.Column('cause_key', sa.String(120), nullable=False),
        sa.Column('cause_name', sa.String(200), nullable=False),
        sa.Column('source', sa.String(30), nullable=False),
        *_base(),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.ForeignKeyConstraint(['lga_id'], ['local_government_areas.id']),
    )
    op.create_index('ix_crop_cases_user_id', 'crop_cases', ['user_id'])
    op.create_index('ix_crop_cases_lga_id', 'crop_cases', ['lga_id'])
    op.create_index('ix_crop_cases_cause_key', 'crop_cases', ['cause_key'])
    op.create_index('ix_crop_cases_lga_cause_created', 'crop_cases', ['lga_id', 'cause_key', 'created_at'])

    op.create_table(
        'outbreak_alerts',
        sa.Column('lga_id', sa.UUID(), nullable=False),
        sa.Column('cause_key', sa.String(120), nullable=False),
        sa.Column('cause_name', sa.String(200), nullable=False),
        sa.Column('crop_text', sa.String(100), nullable=True),
        sa.Column('farmers', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('first_seen', sa.DateTime(timezone=True), nullable=False),
        sa.Column('last_seen', sa.DateTime(timezone=True), nullable=False),
        sa.Column('note', sa.Text(), nullable=True),
        sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
        *_base(),
        sa.ForeignKeyConstraint(['lga_id'], ['local_government_areas.id']),
    )
    op.create_index('ix_outbreak_alerts_lga_id', 'outbreak_alerts', ['lga_id'])
    op.create_index('ix_outbreak_alerts_lga_cause', 'outbreak_alerts', ['lga_id', 'cause_key'])

    op.create_table(
        'field_visits',
        sa.Column('complaint_id', sa.UUID(), nullable=False),
        sa.Column('farmer_user_id', sa.UUID(), nullable=False),
        sa.Column('officer_id', sa.UUID(), nullable=False),
        sa.Column('lga_id', sa.UUID(), nullable=False),
        sa.Column('scheduled_for', sa.DateTime(timezone=True), nullable=False),
        sa.Column('purpose', sa.String(300), nullable=False),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('outcome', sa.Text(), nullable=True),
        sa.Column('created_by_id', sa.UUID(), nullable=False),
        *_base(),
        sa.ForeignKeyConstraint(['complaint_id'], ['complaints.id']),
        sa.ForeignKeyConstraint(['farmer_user_id'], ['users.id']),
        sa.ForeignKeyConstraint(['officer_id'], ['extension_officers.id']),
        sa.ForeignKeyConstraint(['lga_id'], ['local_government_areas.id']),
        sa.ForeignKeyConstraint(['created_by_id'], ['users.id']),
    )
    for column in ('complaint_id', 'farmer_user_id', 'officer_id', 'lga_id', 'status'):
        op.create_index(f'ix_field_visits_{column}', 'field_visits', [column])

    op.create_table(
        'service_feedback',
        sa.Column('complaint_id', sa.UUID(), nullable=False),
        sa.Column('user_id', sa.UUID(), nullable=False),
        sa.Column('officer_id', sa.UUID(), nullable=True),
        sa.Column('rating', sa.Integer(), nullable=False),
        sa.Column('comment', sa.Text(), nullable=True),
        *_base(),
        sa.ForeignKeyConstraint(['complaint_id'], ['complaints.id']),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.ForeignKeyConstraint(['officer_id'], ['extension_officers.id']),
    )
    op.create_index('ix_service_feedback_complaint_id', 'service_feedback', ['complaint_id'], unique=True)
    op.create_index('ix_service_feedback_user_id', 'service_feedback', ['user_id'])
    op.create_index('ix_service_feedback_officer_id', 'service_feedback', ['officer_id'])

    op.create_table(
        'input_requests',
        sa.Column('user_id', sa.UUID(), nullable=False),
        sa.Column('lga_id', sa.UUID(), nullable=False),
        sa.Column('input_type', sa.String(20), nullable=False),
        sa.Column('item', sa.String(120), nullable=False),
        sa.Column('quantity_kg', sa.Integer(), nullable=False),
        sa.Column('season', sa.String(40), nullable=False),
        sa.Column('reason', sa.Text(), nullable=True),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('decision_note', sa.Text(), nullable=True),
        sa.Column('decided_by_id', sa.UUID(), nullable=True),
        sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
        *_base(),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.ForeignKeyConstraint(['lga_id'], ['local_government_areas.id']),
        sa.ForeignKeyConstraint(['decided_by_id'], ['users.id']),
    )
    op.create_index('ix_input_requests_user_id', 'input_requests', ['user_id'])
    op.create_index('ix_input_requests_lga_id', 'input_requests', ['lga_id'])
    op.create_index('ix_input_requests_status', 'input_requests', ['status'])


def downgrade() -> None:
    for table in ('input_requests', 'service_feedback', 'field_visits', 'outbreak_alerts', 'crop_cases', 'market_prices', 'farm_entries', 'farm_fields'):
        op.drop_table(table)

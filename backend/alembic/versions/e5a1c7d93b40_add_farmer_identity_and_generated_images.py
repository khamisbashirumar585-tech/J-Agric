"""add farmer identity (NIN + photo) and generated images

Revision ID: e5a1c7d93b40
Revises: c9e1a5d72f48
Create Date: 2026-12-27 06:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'e5a1c7d93b40'
down_revision: Union[str, None] = 'c9e1a5d72f48'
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
        'farmer_identities',
        sa.Column('user_id', sa.UUID(), nullable=False),
        sa.Column('nin_encrypted', sa.Text(), nullable=False),
        sa.Column('nin_hash', sa.String(64), nullable=False),
        sa.Column('nin_last4', sa.String(4), nullable=False),
        sa.Column('consent_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('photo', sa.LargeBinary(), nullable=True),
        sa.Column('photo_content_type', sa.String(40), nullable=False, server_default='image/jpeg'),
        sa.Column('face_score', sa.Float(), nullable=True),
        sa.Column('status', sa.String(20), nullable=False, server_default='pending'),
        sa.Column('verification_method', sa.String(40), nullable=True),
        sa.Column('reviewed_by_id', sa.UUID(), nullable=True),
        sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('review_note', sa.Text(), nullable=True),
        *_base(),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.ForeignKeyConstraint(['reviewed_by_id'], ['users.id']),
    )
    op.create_index('ix_farmer_identities_user_id', 'farmer_identities', ['user_id'], unique=True)
    op.create_index('ix_farmer_identities_nin_hash', 'farmer_identities', ['nin_hash'], unique=True)
    op.create_index('ix_farmer_identities_status', 'farmer_identities', ['status'])

    op.create_table(
        'generated_images',
        sa.Column('user_id', sa.UUID(), nullable=False),
        sa.Column('prompt_hash', sa.String(64), nullable=False),
        sa.Column('prompt', sa.Text(), nullable=False),
        sa.Column('content', sa.LargeBinary(), nullable=True),
        sa.Column('content_type', sa.String(40), nullable=False, server_default='image/png'),
        sa.Column('provider', sa.String(40), nullable=False),
        sa.Column('model', sa.String(80), nullable=False),
        *_base(),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
    )
    op.create_index('ix_generated_images_user_id', 'generated_images', ['user_id'])
    op.create_index('ix_generated_images_user_prompt', 'generated_images', ['user_id', 'prompt_hash'], unique=True)


def downgrade() -> None:
    op.drop_table('generated_images')
    op.drop_table('farmer_identities')

"""Add early-exit lock, operator ignore, manual entry flag and observations

Revision ID: 0002_early_lock_and_observations
Revises: 0001_initial_schema
Create Date: 2026-12-15 21:35:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_early_lock_and_observations"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "access_events",
        sa.Column("is_manual_entry", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "access_events",
        sa.Column("is_ignored", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "access_events",
        sa.Column("observation", sa.Text(), nullable=True),
    )
    op.add_column(
        "access_events",
        sa.Column("operator_name", sa.String(length=160), nullable=True),
    )
    op.add_column(
        "system_settings",
        sa.Column("entry_exit_lock_minutes", sa.Integer(), nullable=False, server_default="20"),
    )


def downgrade() -> None:
    op.drop_column("system_settings", "entry_exit_lock_minutes")
    op.drop_column("access_events", "operator_name")
    op.drop_column("access_events", "observation")
    op.drop_column("access_events", "is_ignored")
    op.drop_column("access_events", "is_manual_entry")

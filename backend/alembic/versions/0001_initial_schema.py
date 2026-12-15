"""Initial schema for CES Sarom School Access Control

Revision ID: 0001_initial_schema
Revises: None
Create Date: 2026-12-15 20:30:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("full_name", sa.String(length=255), nullable=False),
        sa.Column("hashed_password", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=50), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    op.create_table(
        "devices",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("device_code", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("location", sa.String(length=200), nullable=False),
        sa.Column("adapter_type", sa.String(length=80), nullable=False),
        sa.Column("api_token_hash", sa.String(length=128), nullable=False),
        sa.Column("endpoint_url", sa.String(length=500), nullable=True),
        sa.Column("pull_auth_token", sa.String(length=255), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_devices_device_code", "devices", ["device_code"], unique=True)
    op.create_index("ix_devices_api_token_hash", "devices", ["api_token_hash"], unique=False)

    op.create_table(
        "students",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("full_name", sa.String(length=255), nullable=False),
        sa.Column("enrollment_code", sa.String(length=80), nullable=False),
        sa.Column("grade_class", sa.String(length=100), nullable=False),
        sa.Column("card_uid", sa.String(length=64), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("notify_guardians", sa.Boolean(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_students_full_name", "students", ["full_name"], unique=False)
    op.create_index("ix_students_enrollment_code", "students", ["enrollment_code"], unique=True)
    op.create_index("ix_students_grade_class", "students", ["grade_class"], unique=False)
    op.create_index("ix_students_card_uid", "students", ["card_uid"], unique=True)
    op.create_index("ix_students_is_active", "students", ["is_active"], unique=False)

    op.create_table(
        "guardians",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("full_name", sa.String(length=255), nullable=False),
        sa.Column("relationship_type", sa.String(length=80), nullable=False),
        sa.Column("phone", sa.String(length=40), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("receive_notifications", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_guardians_student_id", "guardians", ["student_id"], unique=False)

    op.create_table(
        "access_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("device_id", sa.Integer(), nullable=False),
        sa.Column("external_event_id", sa.String(length=160), nullable=False),
        sa.Column("student_id", sa.Integer(), nullable=True),
        sa.Column("raw_card_uid", sa.String(length=128), nullable=False),
        sa.Column("card_uid", sa.String(length=64), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ingested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("school_date", sa.Date(), nullable=False),
        sa.Column("event_type", sa.String(length=32), nullable=False),
        sa.Column("forced_direction", sa.String(length=16), nullable=True),
        sa.Column("is_offline_sync", sa.Boolean(), nullable=False),
        sa.Column("recalculated", sa.Boolean(), nullable=False),
        sa.Column("rapid_turnaround", sa.Boolean(), nullable=False),
        sa.Column("raw_payload", sa.JSON(), nullable=True),
        sa.ForeignKeyConstraint(["device_id"], ["devices.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("device_id", "external_event_id", name="uq_device_external_event"),
    )
    op.create_index("ix_access_events_device_id", "access_events", ["device_id"], unique=False)
    op.create_index("ix_access_events_student_id", "access_events", ["student_id"], unique=False)
    op.create_index("ix_access_events_card_uid", "access_events", ["card_uid"], unique=False)
    op.create_index("ix_access_events_occurred_at", "access_events", ["occurred_at"], unique=False)
    op.create_index("ix_access_events_school_date", "access_events", ["school_date"], unique=False)
    op.create_index(
        "ix_access_events_student_school_date",
        "access_events",
        ["student_id", "school_date", "occurred_at"],
        unique=False,
    )
    op.create_index(
        "ix_access_events_school_date_type",
        "access_events",
        ["school_date", "event_type"],
        unique=False,
    )

    op.create_table(
        "unknown_card_reads",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("card_uid", sa.String(length=64), nullable=False),
        sa.Column("raw_card_uid", sa.String(length=128), nullable=False),
        sa.Column("device_code", sa.String(length=100), nullable=False),
        sa.Column("read_count", sa.Integer(), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_student_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["resolved_student_id"], ["students.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_unknown_card_reads_card_uid", "unknown_card_reads", ["card_uid"], unique=True
    )
    op.create_index(
        "ix_unknown_card_reads_last_seen_at", "unknown_card_reads", ["last_seen_at"], unique=False
    )

    op.create_table(
        "notification_logs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("access_event_id", sa.Integer(), nullable=False),
        sa.Column("guardian_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("response_code", sa.Integer(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["access_event_id"], ["access_events.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["guardian_id"], ["guardians.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_notification_logs_access_event_id",
        "notification_logs",
        ["access_event_id"],
        unique=False,
    )
    op.create_index(
        "ix_notification_logs_guardian_id",
        "notification_logs",
        ["guardian_id"],
        unique=False,
    )

    op.create_table(
        "system_settings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("notifications_enabled", sa.Boolean(), nullable=False),
        sa.Column("webhook_url", sa.String(length=500), nullable=False),
        sa.Column("webhook_secret", sa.String(length=255), nullable=False),
        sa.Column("debounce_seconds", sa.Integer(), nullable=False),
        sa.Column("min_dwell_warning_minutes", sa.Integer(), nullable=False),
        sa.Column("notify_on_entry", sa.Boolean(), nullable=False),
        sa.Column("notify_on_exit", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    op.drop_table("system_settings")
    op.drop_table("notification_logs")
    op.drop_table("unknown_card_reads")
    op.drop_table("access_events")
    op.drop_table("guardians")
    op.drop_table("students")
    op.drop_table("devices")
    op.drop_table("users")

"""Add Salas (14 classrooms), GradeHoraria, PresencaAula and SyncSigaLog tables

Revision ID: 0003_salas_grade_siga
Revises: 0002_early_lock_and_observations
Create Date: 2026-12-21 16:20:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003_salas_grade_siga"
down_revision: Union[str, None] = "0002_early_lock_and_observations"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "salas",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("codigo", sa.String(length=80), nullable=False),
        sa.Column("nome", sa.String(length=200), nullable=False),
        sa.Column("turma_padrao", sa.String(length=100), nullable=True),
        sa.Column("capacidade", sa.Integer(), nullable=True),
        sa.Column("leitor_usb_label", sa.String(length=160), nullable=True),
        sa.Column("device_id", sa.Integer(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("last_read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["device_id"], ["devices.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_salas_codigo", "salas", ["codigo"], unique=True)
    op.create_index("ix_salas_turma_padrao", "salas", ["turma_padrao"], unique=False)
    op.create_index("ix_salas_is_active", "salas", ["is_active"], unique=False)

    op.create_table(
        "grades_horarias",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("sala_id", sa.Integer(), nullable=False),
        sa.Column("turma", sa.String(length=100), nullable=False),
        sa.Column("disciplina", sa.String(length=160), nullable=False),
        sa.Column("professor_nome", sa.String(length=200), nullable=True),
        sa.Column("dia_semana", sa.Integer(), nullable=False),
        sa.Column("hora_inicio", sa.Time(timezone=False), nullable=False),
        sa.Column("hora_fim", sa.Time(timezone=False), nullable=False),
        sa.Column("tolerancia_antes_min", sa.Integer(), nullable=False, server_default="10"),
        sa.Column("tolerancia_atraso_min", sa.Integer(), nullable=False, server_default="15"),
        sa.Column("siga_diario_id", sa.String(length=100), nullable=True),
        sa.Column("siga_turma_id", sa.String(length=100), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["sala_id"], ["salas.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_grades_horarias_sala_id", "grades_horarias", ["sala_id"], unique=False)
    op.create_index("ix_grades_horarias_turma", "grades_horarias", ["turma"], unique=False)
    op.create_index("ix_grades_horarias_dia_semana", "grades_horarias", ["dia_semana"], unique=False)
    op.create_index(
        "ix_grades_sala_dia_ativo",
        "grades_horarias",
        ["sala_id", "dia_semana", "is_active"],
        unique=False,
    )

    op.create_table(
        "presencas_aula",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("sala_id", sa.Integer(), nullable=False),
        sa.Column("grade_horaria_id", sa.Integer(), nullable=True),
        sa.Column("student_id", sa.Integer(), nullable=True),
        sa.Column("device_id", sa.Integer(), nullable=False),
        sa.Column("external_event_id", sa.String(length=160), nullable=False),
        sa.Column("school_date", sa.Date(), nullable=False),
        sa.Column("raw_card_uid", sa.String(length=128), nullable=False),
        sa.Column("card_uid", sa.String(length=64), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ingested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("origem", sa.String(length=32), nullable=False),
        sa.Column("siga_sync_status", sa.String(length=32), nullable=False),
        sa.Column("observacao", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["device_id"], ["devices.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["grade_horaria_id"], ["grades_horarias.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["sala_id"], ["salas.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "device_id", "external_event_id", name="uq_presenca_device_external_event"
        ),
    )
    op.create_index("ix_presencas_aula_sala_id", "presencas_aula", ["sala_id"], unique=False)
    op.create_index(
        "ix_presencas_aula_grade_horaria_id", "presencas_aula", ["grade_horaria_id"], unique=False
    )
    op.create_index("ix_presencas_aula_student_id", "presencas_aula", ["student_id"], unique=False)
    op.create_index("ix_presencas_aula_device_id", "presencas_aula", ["device_id"], unique=False)
    op.create_index("ix_presencas_aula_school_date", "presencas_aula", ["school_date"], unique=False)
    op.create_index("ix_presencas_aula_card_uid", "presencas_aula", ["card_uid"], unique=False)
    op.create_index("ix_presencas_aula_occurred_at", "presencas_aula", ["occurred_at"], unique=False)
    op.create_index(
        "ix_presenca_student_grade_date",
        "presencas_aula",
        ["student_id", "grade_horaria_id", "school_date"],
        unique=False,
    )
    op.create_index(
        "ix_presenca_sala_date",
        "presencas_aula",
        ["sala_id", "school_date", "occurred_at"],
        unique=False,
    )

    op.create_table(
        "sync_siga_logs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("idempotency_key", sa.String(length=180), nullable=False),
        sa.Column("presenca_aula_id", sa.Integer(), nullable=False),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("grade_horaria_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("siga_endpoint", sa.String(length=500), nullable=True),
        sa.Column("request_payload", sa.JSON(), nullable=True),
        sa.Column("response_summary", sa.Text(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("last_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["grade_horaria_id"], ["grades_horarias.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["presenca_aula_id"], ["presencas_aula.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_sync_siga_logs_idempotency_key", "sync_siga_logs", ["idempotency_key"], unique=True
    )
    op.create_index(
        "ix_sync_siga_logs_presenca_aula_id", "sync_siga_logs", ["presenca_aula_id"], unique=False
    )
    op.create_index(
        "ix_sync_siga_logs_student_id", "sync_siga_logs", ["student_id"], unique=False
    )
    op.create_index(
        "ix_sync_siga_logs_grade_horaria_id", "sync_siga_logs", ["grade_horaria_id"], unique=False
    )
    op.create_index("ix_sync_siga_logs_status", "sync_siga_logs", ["status"], unique=False)


def downgrade() -> None:
    op.drop_table("sync_siga_logs")
    op.drop_table("presencas_aula")
    op.drop_table("grades_horarias")
    op.drop_table("salas")

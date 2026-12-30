"""Day-to-day operations: auto close, authorized exit, class location, substitute teacher, closing reports

Revision ID: 0005_gestao_dia_a_dia
Revises: 0004_presenca_disciplina_efetiva
Create Date: 2026-12-29 18:30:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0005_gestao_dia_a_dia"
down_revision: Union[str, None] = "0004_presenca_disciplina_efetiva"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "access_events",
        sa.Column("auto_closed", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "access_events", sa.Column("authorized_by", sa.String(length=160), nullable=True)
    )
    op.add_column(
        "presencas_aula", sa.Column("local_aula", sa.String(length=120), nullable=True)
    )
    op.add_column(
        "presencas_aula",
        sa.Column("professor_substituto", sa.String(length=200), nullable=True),
    )
    op.create_table(
        "professores_disciplinas",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("turma", sa.String(length=100), nullable=False, index=True),
        sa.Column("disciplina", sa.String(length=160), nullable=False),
        sa.Column("professor_nome", sa.String(length=200), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("turma", "disciplina", name="uq_professor_turma_disciplina"),
    )
    op.create_table(
        "daily_closing_reports",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("school_date", sa.Date(), nullable=False, unique=True, index=True),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("pdf_content", sa.LargeBinary(), nullable=False),
        sa.Column("summary", sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("daily_closing_reports")
    op.drop_table("professores_disciplinas")
    op.drop_column("presencas_aula", "professor_substituto")
    op.drop_column("presencas_aula", "local_aula")
    op.drop_column("access_events", "authorized_by")
    op.drop_column("access_events", "auto_closed")

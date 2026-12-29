"""Add disciplina_efetiva and turma_efetiva to presencas_aula

Revision ID: 0004_presenca_disciplina_efetiva
Revises: 0003_salas_grade_siga
Create Date: 2026-12-29 17:30:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0004_presenca_disciplina_efetiva"
down_revision: Union[str, None] = "0003_salas_grade_siga"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "presencas_aula",
        sa.Column("disciplina_efetiva", sa.String(length=160), nullable=True),
    )
    op.add_column(
        "presencas_aula",
        sa.Column("turma_efetiva", sa.String(length=100), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("presencas_aula", "turma_efetiva")
    op.drop_column("presencas_aula", "disciplina_efetiva")

"""Leitura local de diários e matrizes de frequência exportados pelo SIGA."""

from datetime import date
import re
from typing import Any


def _date(value: str) -> date:
    return date.fromisoformat(value[:10])


def resolve_diary(
    rows: list[dict[str, Any]], *, periodo: int, turma: int,
    disciplina: int, data_aula: date,
) -> dict[str, Any] | None:
    """Seleciona a fase regular correspondente à data da aula."""
    candidates = []
    for row in rows:
        if (row.get("periodo_id"), row.get("turma"), row.get("disciplina")) != (
            periodo, turma, disciplina
        ):
            continue
        phase = str(row.get("fase_nota_nome", "")).strip()
        if re.match(r"^rec(?:\b|\s|\.)", phase, re.IGNORECASE):
            continue
        try:
            start = _date(row["data_inicial_fase_nota"])
            end = _date(row["data_final_fase_nota"])
            deadline = _date(row["data_limite_digitacao"])
        except (KeyError, TypeError, ValueError):
            continue
        if start <= data_aula <= max(end, deadline):
            candidates.append((data_aula <= end, row))
    if not candidates:
        return None
    regular = [row for in_period, row in candidates if in_period]
    selected = regular or [row for _, row in candidates]
    if len(selected) != 1:
        raise ValueError("Mais de um diário corresponde à data da aula.")
    return selected[0]


def parse_student_key(key: str) -> tuple[int, int]:
    """Interpreta a chave de matriz ordem#id_aluno."""
    match = re.fullmatch(r"(\d+)#(\d+)", key)
    if not match:
        raise ValueError(f"Chave de aluno inválida: {key!r}")
    return int(match[1]), int(match[2])


def pending_frequency(row: dict[str, Any]) -> bool:
    """Identifica registros encerrados sem situação de presença definida."""
    return bool(row.get("data_final")) and row.get("st_presenca_falta") is None

def parse_frequency_matrix(
    matrix: dict[str, Any], *, diario_aula_id: int
) -> tuple[dict[int, str], list[int]]:
    """Extrai P/F da aula e separa alunos com frequência indefinida e data final."""
    frequencies: dict[int, str] = {}
    closed: list[int] = []
    for key, entries in matrix.items():
        if key.startswith("_"):
            continue
        _, student_id = parse_student_key(key)
        for row in entries:
            if row.get("id_diario_aula") != diario_aula_id:
                continue
            if row.get("id_aluno") != student_id:
                raise ValueError("Aluno divergente na matriz de frequência.")
            if pending_frequency(row):
                closed.append(student_id)
                continue
            status = row.get("st_presenca_falta")
            if status in ("P", "F"):
                frequencies[student_id] = status
    return frequencies, closed

"""Vínculos acadêmicos locais para os identificadores do SIGA."""

from dataclasses import dataclass
from datetime import date
from typing import Mapping


class MissingAcademicLink(ValueError):
    """Vínculo acadêmico ausente para uma turma ou aluno."""


@dataclass(frozen=True)
class AcademicLinks:
    classes: Mapping[tuple[str, str], tuple[str, str]]
    students: Mapping[str, str]

    def resolve(self, turma: str, disciplina: str, aluno: str) -> tuple[str, str, str]:
        try:
            siga_turma, siga_disciplina = self.classes[(turma, disciplina)]
            siga_aluno = self.students[aluno]
        except KeyError as exc:
            raise MissingAcademicLink("Vínculo acadêmico ausente.") from exc
        if not all((siga_turma, siga_disciplina, siga_aluno)):
            raise MissingAcademicLink("Vínculo acadêmico incompleto.")
        return siga_turma, siga_disciplina, siga_aluno


def attendance_key(
    day: date, turma: str, disciplina: str, student_id: int
) -> str:
    """Identifica uma frequência pela turma e disciplina efetivas."""
    if not turma.strip() or not disciplina.strip():
        raise ValueError("Turma e disciplina são obrigatórias.")
    # Prefixos de comprimento evitam ambiguidades entre identificadores.
    turma = turma.strip()
    disciplina = disciplina.strip()
    return f"siga:{day.isoformat()}:t{len(turma)}:{turma}:d{len(disciplina)}:{disciplina}:s{student_id}"

def load_academic_links(path: str) -> AcademicLinks:
    """Carrega vínculos explícitos de um arquivo JSON."""
    import json
    from pathlib import Path

    file = Path(path)
    if not file.is_file():
        return AcademicLinks({}, {})
    data = json.loads(file.read_text(encoding="utf-8-sig"))
    classes = {}
    for row in data.get("classes", []):
        key = (str(row["turma_local_id"]), str(row["disciplina_local_id"]))
        if key in classes:
            raise ValueError("Vínculo de turma e disciplina duplicado.")
        classes[key] = (str(row["siga_turma_id"]), str(row["siga_disciplina_id"]))
    students = {str(k): str(v) for k, v in data.get("students", {}).items()}
    return AcademicLinks(classes, students)

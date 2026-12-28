"""Testes rápidos (sem rede) dos scripts de QA e do empacotador das salas."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from seed_and_validate import (  # noqa: E402
    build_desired_grades,
    generate_synthetic_students,
    suggest_class,
    validate_csv_bytes,
)
from simulate_school_day import build_day_plan  # noqa: E402


def test_csv_validator_detects_duplicates_bad_class_empty_lines_and_latin1():
    csv_text = (
        "nome;matricula;turma\n"
        "João Araújo;M001;6º Ano EF\n"
        "\n"
        "Maria Luíza;M002;6 ano\n"
        "Pedro Lima;M001;7º Ano EF\n"
        "Ana Souza;M003;Turma X\n"
        ";M004;1º Ano EM\n"
    )
    rep = validate_csv_bytes(csv_text.encode("latin-1"))
    assert rep.encoding == "latin-1"
    assert len(rep.valid_rows) == 2
    assert rep.valid_rows[1]["turma"] == "6º Ano EF"
    joined = " ".join(rep.errors)
    assert "duplicada" in joined and "fora do padrão" in joined and "nome vazio" in joined
    assert any("vazia" in w for w in rep.warnings)
    assert not rep.ok


def test_suggest_class_normalizes_common_spellings():
    assert suggest_class("maternal 1") == "Maternal I"
    assert suggest_class("1 periodo") == "1º Período"
    assert suggest_class("3 ano em") == "3º Ano EM"
    assert suggest_class("Turma X") is None


def test_synthetic_generator_and_full_timetable():
    students = generate_synthetic_students(260)
    assert len(students) == 260
    assert len({s["matricula"] for s in students}) == 260
    assert len({s["cartao"] for s in students}) == 260
    assert len(build_desired_grades(15)) == (14 * 5 * 6) + (2 * 5 * 5)


def test_day_plan_expected_counts():
    raw = generate_synthetic_students(260)
    students = [
        {"id": i, "enrollment_code": s["matricula"], "card_uid": s["cartao"],
         "grade_class": s["turma"], "full_name": s["nome"]}
        for i, s in enumerate(raw, start=1)
    ]
    exp = build_day_plan(students).expected()
    assert exp["portaria_entradas"] == 240
    assert exp["presencas_validas_aula"] == 235
    assert exp["atrasos_late"] == 15
    assert exp["alertas_portaria_x_sala"] == 5
    assert exp["class_mismatch"] == 3

#!/usr/bin/env python3
"""
Gerador e Validador de Dados Reais — CES Sarom (somente stdlib).

Uso:
  # Validar o CSV da secretaria (sem importar)
  python3 scripts/seed_and_validate.py validate alunos.csv
  # Validar e importar via API (só importa se não houver erros, a menos que --force)
  python3 scripts/seed_and_validate.py validate alunos.csv --import
  # Gerar massa sintética: 260 alunos + 260 cartões + 14 salas + grade manhã/tarde
  python3 scripts/seed_and_validate.py seed --students 260 --late-tolerance 15
"""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass, field
import io
from pathlib import Path
import random
import re
import sys
import unicodedata
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sarom_common import (  # noqa: E402
    SALA_TURMA_MANHA,
    SALA_TURMA_TARDE,
    SLOTS_MANHA,
    SLOTS_TARDE,
    STANDARD_CLASSES,
    ApiError,
    SaromApi,
)

SIM_PREFIX = "SIM-"
SIM_CARD_BASE = 71_000_000  # decimal EM4100 de 10 dígitos: 0071000001..0071000260


# ==============================================================================
# 1. Validador de CSV da Secretaria
# ==============================================================================
def _fold(text: str) -> str:
    base = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]", "", base.lower())


_CLASS_BY_FOLD = {_fold(c): c for c in STANDARD_CLASSES}


def suggest_class(raw: str) -> str | None:
    """Sugere a turma padrão para grafias comuns (ex.: '6 ano', '6º ano ef', 'maternal 1')."""
    f = _fold(raw).replace("serie", "ano")
    if f in _CLASS_BY_FOLD:
        return _CLASS_BY_FOLD[f]
    f = f.replace("maternal1", "maternali").replace("maternal2", "maternalii")
    if f in _CLASS_BY_FOLD:
        return _CLASS_BY_FOLD[f]
    mp = re.match(r"^(\d)o?periodo$", f)
    if mp and f"{mp.group(1)}º Período" in STANDARD_CLASSES:
        return f"{mp.group(1)}º Período"
    m = re.match(r"^(\d)o?ano(ef|em|medio|fundamental)?$", f)
    if m:
        num, seg = m.group(1), m.group(2) or ""
        seg_code = "EM" if seg in ("em", "medio") else "EF"
        cand = f"{num}º Ano {seg_code}"
        if cand in STANDARD_CLASSES:
            return cand
    return None


@dataclass
class CsvReport:
    encoding: str = "utf-8"
    delimiter: str = ";"
    total_rows: int = 0
    valid_rows: list[dict[str, str]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    per_class: Counter = field(default_factory=Counter)

    @property
    def ok(self) -> bool:
        return not self.errors


def decode_csv_bytes(raw: bytes) -> tuple[str, str]:
    try:
        return raw.decode("utf-8-sig"), "utf-8"
    except UnicodeDecodeError:
        return raw.decode("latin-1"), "latin-1"


def validate_csv_bytes(raw: bytes) -> CsvReport:
    import csv

    rep = CsvReport()
    text, rep.encoding = decode_csv_bytes(raw)
    if rep.encoding == "latin-1":
        rep.warnings.append(
            "Arquivo em Latin-1/Windows-1252 (Excel BR). Será convertido para UTF-8 antes de importar."
        )
    if "\ufffd" in text:
        rep.warnings.append("Caracteres inválidos (�) encontrados — confira acentuação dos nomes.")

    first_line = text.splitlines()[0] if text.strip() else ""
    for ln, line in enumerate(text.splitlines()[1:], start=2):
        if not line.strip(" ;,\t"):
            rep.warnings.append(f"Linha {ln}: vazia (ignorada).")
    rep.delimiter = ";" if first_line.count(";") >= first_line.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=rep.delimiter)
    headers = {(h or "").strip().lower(): h for h in (reader.fieldnames or [])}
    aliases = {"nome": ("nome", "aluno", "full_name"), "matricula": ("matricula", "matrícula", "ra", "enrollment_code"),
               "turma": ("turma", "classe", "grade_class")}
    col: dict[str, str] = {}
    for key, opts in aliases.items():
        for o in opts:
            if o in headers:
                col[key] = headers[o]
                break
        else:
            rep.errors.append(f"Coluna obrigatória ausente: '{key}' (cabeçalho encontrado: {list(headers)})")
    if rep.errors:
        return rep

    seen: dict[str, int] = {}
    for row in reader:
        line_no = reader.line_num
        values = [(v or "").strip() for v in row.values() if isinstance(v, str)]
        if not any(values):
            continue
        rep.total_rows += 1
        nome = (row.get(col["nome"]) or "").strip()
        matricula = (row.get(col["matricula"]) or "").strip()
        turma_raw = (row.get(col["turma"]) or "").strip()
        line_errors: list[str] = []
        if len(nome) < 3:
            line_errors.append("nome vazio ou muito curto")
        if not matricula:
            line_errors.append("matrícula vazia")
        elif matricula.upper() in seen:
            line_errors.append(f"matrícula '{matricula}' duplicada (já na linha {seen[matricula.upper()]})")
        turma = turma_raw if turma_raw in STANDARD_CLASSES else suggest_class(turma_raw)
        if turma is None:
            line_errors.append(f"turma '{turma_raw}' fora do padrão (Maternal I .. 3º Ano EM)")
        elif turma != turma_raw:
            rep.warnings.append(f"Linha {line_no}: turma '{turma_raw}' será normalizada para '{turma}'.")
        if line_errors:
            rep.errors.append(f"Linha {line_no} ({nome or '?'}): " + "; ".join(line_errors))
            continue
        seen[matricula.upper()] = line_no
        rep.per_class[turma] += 1
        rep.valid_rows.append({"nome": nome, "matricula": matricula, "turma": turma or ""})
    if rep.total_rows == 0:
        rep.errors.append("Nenhuma linha de aluno encontrada.")
    return rep


def print_csv_report(rep: CsvReport, path: str) -> None:
    print(f"\n=== Validação do CSV da Secretaria: {path} ===")
    print(f"Encoding: {rep.encoding} | Separador: '{rep.delimiter}' | Linhas: {rep.total_rows} | Válidas: {len(rep.valid_rows)}")
    if rep.per_class:
        print("\nAlunos por turma:")
        for c in STANDARD_CLASSES:
            if rep.per_class.get(c):
                print(f"  {c:<14} {rep.per_class[c]:>4}")
    for w in rep.warnings:
        print(f"  [AVISO] {w}")
    for e in rep.errors:
        print(f"  [ERRO]  {e}")
    print("\nResultado:", "APTO PARA IMPORTAÇÃO ✅" if rep.ok else f"{len(rep.errors)} ERRO(S) — corrija antes de importar ❌")


def rows_to_import_csv(rows: list[dict[str, str]]) -> bytes:
    lines = ["nome;matricula;turma"] + [f"{r['nome']};{r['matricula']};{r['turma']}" for r in rows]
    return ("\n".join(lines) + "\n").encode("utf-8")


def import_via_api(api: SaromApi, rows: list[dict[str, str]]) -> dict:
    boundary = uuid.uuid4().hex
    body = (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"alunos.csv\"\r\n"
        "Content-Type: text/csv\r\n\r\n"
    ).encode() + rows_to_import_csv(rows) + f"\r\n--{boundary}--\r\n".encode()
    return api.post(
        "/api/v1/students/import-csv",
        raw_body=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )


# ==============================================================================
# 2. Gerador de massa sintética realista
# ==============================================================================
FIRST_NAMES = ["Ana", "Pedro", "Lucas", "Maria", "João", "Beatriz", "Gabriel", "Laura", "Rafael", "Sofia",
               "Miguel", "Helena", "Arthur", "Alice", "Davi", "Valentina", "Enzo", "Manuela", "Heitor", "Isadora",
               "Bernardo", "Lívia", "Samuel", "Cecília", "Theo", "Giovanna", "Lorenzo", "Mariana", "Benício", "Clara"]
LAST_NAMES = ["Silva", "Santos", "Oliveira", "Souza", "Rodrigues", "Ferreira", "Alves", "Pereira", "Lima",
              "Gomes", "Costa", "Ribeiro", "Martins", "Carvalho", "Almeida", "Lopes", "Soares", "Fernandes",
              "Vieira", "Barbosa", "Rocha", "Dias", "Nascimento", "Andrade", "Moreira", "Nunes", "Mendes"]


def sim_card_decimal(n: int) -> str:
    return f"{SIM_CARD_BASE + n:010d}"


def generate_synthetic_students(total: int = 260, seed: int = 1435) -> list[dict[str, str]]:
    rng = random.Random(seed)
    out: list[dict[str, str]] = []
    used_names: set[str] = set()
    for n in range(1, total + 1):
        turma = STANDARD_CLASSES[(n - 1) % len(STANDARD_CLASSES)]
        while True:
            name = f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)} {rng.choice(LAST_NAMES)}"
            if name not in used_names:
                used_names.add(name)
                break
        out.append({
            "nome": name,
            "matricula": f"{SIM_PREFIX}{n:04d}",
            "turma": turma,
            "cartao": sim_card_decimal(n),
        })
    return out


def build_desired_grades(late_tolerance: int) -> list[dict]:
    grades: list[dict] = []
    disc_manha = ["Língua Portuguesa", "Matemática", "Ciências", "História", "Geografia", "Inglês"]
    disc_tarde = ["Linguagem Oral", "Psicomotricidade", "Artes", "Música", "Recreação Dirigida"]
    for shift_map, slots, discs in ((SALA_TURMA_MANHA, SLOTS_MANHA, disc_manha), (SALA_TURMA_TARDE, SLOTS_TARDE, disc_tarde)):
        for sala, turma in shift_map.items():
            for dia in range(5):
                for idx, (ini, fim) in enumerate(slots):
                    grades.append({
                        "sala_codigo": sala, "turma": turma, "disciplina": discs[idx], "dia_semana": dia,
                        "hora_inicio": f"{ini}:00", "hora_fim": f"{fim}:00", "tolerancia_antes_min": 10,
                        "tolerancia_atraso_min": late_tolerance,
                        "siga_diario_id": f"1435-{sala.upper()}-{turma}-D{dia + 1}-A{idx + 1}",
                        "siga_turma_id": turma,
                    })
    return grades


def run_seed(api: SaromApi, total: int, late_tolerance: int) -> dict:
    stats = Counter()
    salas = api.post("/api/v1/salas/seed-14")
    sala_by_code = {s["codigo"]: s for s in salas}

    existing = {s["enrollment_code"]: s for s in api.get(f"/api/v1/students?search={SIM_PREFIX}")}
    for st in generate_synthetic_students(total):
        if st["matricula"] in existing:
            stats["alunos_existentes"] += 1
            continue
        try:
            api.post("/api/v1/students", {
                "full_name": st["nome"], "enrollment_code": st["matricula"],
                "grade_class": st["turma"], "card_uid": st["cartao"], "is_active": True,
            })
            stats["alunos_criados"] += 1
        except ApiError as exc:
            stats["alunos_erro"] += 1
            print(f"  [ERRO] {st['matricula']}: {exc}")

    current = api.get("/api/v1/salas/grades")
    idx = {(g["sala_id"], g["turma"], g["dia_semana"], g["hora_inicio"][:5]): g for g in current}
    for g in build_desired_grades(late_tolerance):
        sala = sala_by_code[g["sala_codigo"]]
        key = (sala["id"], g["turma"], g["dia_semana"], g["hora_inicio"][:5])
        found = idx.get(key)
        if found:
            if found["tolerancia_atraso_min"] != late_tolerance or found["tolerancia_antes_min"] != 10:
                api.patch(f"/api/v1/salas/grades/{found['id']}",
                          {"tolerancia_atraso_min": late_tolerance, "tolerancia_antes_min": 10})
                stats["grades_ajustadas"] += 1
            else:
                stats["grades_existentes"] += 1
            continue
        payload = {k: v for k, v in g.items() if k != "sala_codigo"}
        payload["sala_id"] = sala["id"]
        api.post("/api/v1/salas/grades", payload)
        stats["grades_criadas"] += 1

    sim_students = api.get(f"/api/v1/students?search={SIM_PREFIX}")
    stats["alunos_sim_total"] = len(sim_students)
    stats["alunos_sim_com_cartao"] = sum(1 for s in sim_students if s.get("card_uid"))
    stats["salas"] = len(salas)
    return dict(stats)


def main() -> int:
    p = argparse.ArgumentParser(description="Validador de CSV e gerador de massa — CES Sarom")
    p.add_argument("--base-url", default=None)
    sub = p.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("validate", help="Valida CSV da secretaria (nome;matricula;turma)")
    v.add_argument("csv_path")
    v.add_argument("--import", dest="do_import", action="store_true")
    v.add_argument("--force", action="store_true", help="Importa as linhas válidas mesmo com erros")
    s = sub.add_parser("seed", help="Gera alunos, cartões, 14 salas e grade completa")
    s.add_argument("--students", type=int, default=260)
    s.add_argument("--late-tolerance", type=int, default=15)
    args = p.parse_args()

    api = SaromApi(args.base_url) if args.base_url else SaromApi()
    if args.cmd == "validate":
        rep = validate_csv_bytes(Path(args.csv_path).read_bytes())
        print_csv_report(rep, args.csv_path)
        if args.do_import:
            if not rep.ok and not args.force:
                print("Importação cancelada (use --force para importar só as linhas válidas).")
                return 2
            api.login()
            print("Importação:", import_via_api(api, rep.valid_rows))
        return 0 if rep.ok else 2

    api.login()
    print(f"\n=== Seed sintético CES Sarom ({args.students} alunos, tolerância {args.late_tolerance} min) ===")
    for k, val in run_seed(api, args.students, args.late_tolerance).items():
        print(f"  {k:<24} {val}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

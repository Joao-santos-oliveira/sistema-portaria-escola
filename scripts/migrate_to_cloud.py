#!/usr/bin/env python3
"""
Migração segura de dados locais (Salas, Grade Horária e Alunos) para o VPS em Nuvem.

Por que o VPS sobe vazio inicialmente?
- O `git push` envia apenas o código-fonte, nunca o volume local do PostgreSQL (`postgres_data`).
- Em produção (`APP_ENV=production`), o bootstrap automático não injeta dados fictícios.

Garantias de segurança e rastreabilidade (Roteiro 2027):
1. Sem credenciais no código: e-mail e senha são lidos via prompt seguro (`getpass`) ou variáveis de ambiente.
2. Proteção contra dados de teste (`SIM-*`): alunos sintéticos gerados pelo simulador (`SIM-0001`...)
   são EXCLUÍDOS POR PADRÃO para não contaminar a base oficial da secretaria na semana assistida.
   (Use `--include-sim-test-data` apenas em ambientes de homologação/teste).
3. Reconciliação idempotente de `card_uid` e responsáveis: se o aluno já existir na nuvem pela matrícula,
   não duplica o aluno, mas preenche `card_uid` pendente (ou atualiza se `--sync-existing-cards`)
   e adiciona responsáveis ainda não cadastrados.
4. Backups locais (`--export-json`) devem ser salvos fora do repositório (ex.: `~/backup_catalogo_sarom.json`).

Exemplos de uso:
  # 1. Migrar as 14 salas + 433 aulas da grade + alunos não-sintéticos (sem SIM-*):
  python3 scripts/migrate_to_cloud.py

  # 2. Migrar APENAS as 14 salas e as 433 aulas da grade horária (deixando alunos p/ o CSV da secretaria):
  python3 scripts/migrate_to_cloud.py --skip-students

  # 3. Exportar snapshot JSON local fora do repositório sem enviar nada:
  python3 scripts/migrate_to_cloud.py --dry-run --export-json ~/backup_catalogo_sarom.json
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
from pathlib import Path
import subprocess
import sys
import urllib.error
import urllib.request

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CLOUD_URL = "https://portaria.cooperativaeducacionalsarom.com"


def extract_local_catalog_from_docker() -> dict:
    """Extrai salas, grades_horarias, students e guardians do container PostgreSQL local."""
    sql = """
    SELECT json_build_object(
      'salas', COALESCE((
        SELECT json_agg(row_to_json(s) ORDER BY s.id)
        FROM (
          SELECT id, codigo, nome, turma_padrao, capacidade, leitor_usb_label, is_active
          FROM salas
        ) s
      ), '[]'::json),
      'grades', COALESCE((
        SELECT json_agg(row_to_json(g) ORDER BY g.dia_semana, g.turma, g.hora_inicio)
        FROM (
          SELECT
            sl.codigo AS sala_codigo,
            gh.turma,
            gh.disciplina,
            gh.professor_nome,
            gh.dia_semana,
            to_char(gh.hora_inicio, 'HH24:MI:SS') AS hora_inicio,
            to_char(gh.hora_fim, 'HH24:MI:SS') AS hora_fim,
            gh.tolerancia_antes_min,
            gh.tolerancia_atraso_min,
            gh.siga_diario_id,
            gh.siga_turma_id,
            gh.is_active
          FROM grades_horarias gh
          JOIN salas sl ON sl.id = gh.sala_id
        ) g
      ), '[]'::json),
      'students', COALESCE((
        SELECT json_agg(row_to_json(st) ORDER BY st.id)
        FROM (
          SELECT
            s.id,
            s.full_name,
            s.enrollment_code,
            s.grade_class,
            s.card_uid,
            s.is_active,
            s.notify_guardians,
            s.notes,
            COALESCE((
              SELECT json_agg(json_build_object(
                'full_name', gd.full_name,
                'relationship_type', gd.relationship_type,
                'phone', gd.phone,
                'email', gd.email,
                'receive_notifications', gd.receive_notifications
              ))
              FROM guardians gd
              WHERE gd.student_id = s.id
            ), '[]'::json) AS guardians
          FROM students s
        ) st
      ), '[]'::json)
    )::text;
    """

    cmd = [
        "docker",
        "exec",
        "-i",
        "sarom-portaria-db",
        "bash",
        "-c",
        'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -t -A -f -',
    ]
    res = subprocess.run(cmd, input=sql, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(
            f"Falha ao ler banco PostgreSQL local via Docker:\n{res.stderr.strip()}"
        )
    raw = res.stdout.strip()
    if not raw:
        raise RuntimeError("Retorno vazio do banco PostgreSQL local.")
    return json.loads(raw)


class CloudClient:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.token: str | None = None

    def request(self, method: str, path: str, payload: dict | None = None):
        url = f"{self.base_url}{path}"
        headers = {"Accept": "application/json"}
        data = None
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if payload is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(payload).encode("utf-8")

        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                body = resp.read().decode("utf-8")
                return json.loads(body) if body else None
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"HTTP {exc.code} em {method} {path}: {detail}") from exc

    def login(self, email: str, password: str) -> dict:
        resp = self.request(
            "POST",
            "/api/v1/auth/login",
            {"email": email.strip(), "password": password},
        )
        self.token = resp["access_token"]
        return resp["user"]


def _is_inside_repo(path: Path) -> bool:
    try:
        path.resolve().relative_to(REPO_ROOT.resolve())
        return True
    except ValueError:
        return False


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Sincroniza Salas, Grade Horária e Alunos locais com o servidor em nuvem."
    )
    parser.add_argument(
        "--cloud-url",
        default=os.environ.get("CLOUD_URL", DEFAULT_CLOUD_URL),
        help=f"URL base do sistema na nuvem (padrão: {DEFAULT_CLOUD_URL})",
    )
    parser.add_argument(
        "--email",
        default=os.environ.get("CLOUD_ADMIN_EMAIL", ""),
        help="E-mail do administrador na nuvem",
    )
    parser.add_argument(
        "--skip-students",
        action="store_true",
        help="Envia apenas as 14 Salas e a Grade Horária (recomendado antes de importar o CSV oficial da secretaria).",
    )
    parser.add_argument(
        "--include-sim-test-data",
        action="store_true",
        help="Inclui alunos sintéticos 'SIM-*' do simulador (DESATIVADO por padrão para proteger produção).",
    )
    parser.add_argument(
        "--sync-existing-cards",
        action="store_true",
        help="Atualiza também o card_uid de alunos já existentes na nuvem quando o cartão local for diferente.",
    )
    parser.add_argument(
        "--from-json",
        default="",
        help="Lê os dados de um arquivo JSON exportado anteriormente em vez do Docker local.",
    )
    parser.add_argument(
        "--export-json",
        default="",
        help="Salva um backup JSON dos dados extraídos (prefira um caminho fora do repositório, ex.: ~/backup_sarom.json).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Apenas exibe o resumo local (e exporta JSON se solicitado), sem enviar para a nuvem.",
    )
    args = parser.parse_args()

    if args.from_json:
        catalog = json.loads(Path(args.from_json).expanduser().read_text(encoding="utf-8"))
        print(f"[local] Catálogo carregado de {args.from_json}")
    else:
        print("[local] Extraindo dados do container PostgreSQL local (sarom-portaria-db)...")
        catalog = extract_local_catalog_from_docker()

    salas_local = catalog.get("salas", [])
    grades_local = catalog.get("grades", [])
    all_students_local = catalog.get("students", [])

    if args.include_sim_test_data:
        students_local = all_students_local
        filtered_sim_count = 0
    else:
        students_local = [
            s
            for s in all_students_local
            if not str(s.get("enrollment_code", "")).strip().upper().startswith("SIM-")
        ]
        filtered_sim_count = len(all_students_local) - len(students_local)

    print(
        f"[resumo local] {len(salas_local)} salas | "
        f"{len(grades_local)} aulas na grade horária | "
        f"{0 if args.skip_students else len(students_local)} alunos selecionados"
        + (
            f" ({filtered_sim_count} alunos sintéticos 'SIM-*' ignorados por segurança)"
            if filtered_sim_count > 0 and not args.skip_students
            else ""
        )
    )

    if args.export_json:
        out_path = Path(args.export_json).expanduser().resolve()
        if _is_inside_repo(out_path):
            print(
                f"[AVISO DE SEGURANÇA] O arquivo '{out_path}' está dentro da pasta do repositório. "
                "Guarde backups de alunos fora do repositório (ex.: ~/backup_catalogo_sarom.json) "
                "e nunca os inclua em commits."
            )
        out_path.write_text(
            json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"[backup] Catálogo salvo em {out_path}")

    if args.dry_run:
        print("[dry-run] Nenhum dado enviado para a nuvem.")
        return 0

    email = args.email.strip() or input(
        f"E-mail de Admin em {args.cloud_url}: "
    ).strip()
    password = os.environ.get("CLOUD_ADMIN_PASSWORD") or getpass.getpass(
        f"Senha de Admin para {email}: "
    )

    client = CloudClient(args.cloud_url)
    user = client.login(email, password)
    if user.get("role") != "admin":
        print(
            "ERRO: A conta informada não possui perfil 'admin' (Diretoria).",
            file=sys.stderr,
        )
        return 1
    print(f"[nuvem] Autenticado como {user.get('full_name')} ({user.get('email')})")

    # 1. Sincronizar Salas
    cloud_salas = client.request("GET", "/api/v1/salas") or []
    sala_id_by_code = {s["codigo"]: s["id"] for s in cloud_salas}
    created_salas = 0
    for s in salas_local:
        code = s["codigo"]
        if code in sala_id_by_code:
            continue
        created = client.request(
            "POST",
            "/api/v1/salas",
            {
                "codigo": code,
                "nome": s["nome"],
                "turma_padrao": s.get("turma_padrao"),
                "capacidade": s.get("capacidade") or 35,
                "leitor_usb_label": s.get("leitor_usb_label"),
                "is_active": bool(s.get("is_active", True)),
            },
        )
        sala_id_by_code[code] = created["id"]
        created_salas += 1
    print(f"[1/3 salas] {created_salas} criadas ({len(sala_id_by_code)} ativas na nuvem)")

    # 2. Sincronizar Grade Horária
    cloud_grades = client.request("GET", "/api/v1/salas/grades") or []
    existing_grade_keys = {
        (
            g["turma"].strip(),
            int(g["dia_semana"]),
            str(g["hora_inicio"])[:5],
            g["disciplina"].strip().lower(),
        )
        for g in cloud_grades
    }
    created_grades = 0
    for g in grades_local:
        key = (
            g["turma"].strip(),
            int(g["dia_semana"]),
            str(g["hora_inicio"])[:5],
            g["disciplina"].strip().lower(),
        )
        if key in existing_grade_keys:
            continue
        target_sala_id = sala_id_by_code.get(g["sala_codigo"])
        if not target_sala_id:
            continue
        client.request(
            "POST",
            "/api/v1/salas/grades",
            {
                "sala_id": target_sala_id,
                "turma": g["turma"],
                "disciplina": g["disciplina"],
                "professor_nome": g.get("professor_nome"),
                "dia_semana": int(g["dia_semana"]),
                "hora_inicio": g["hora_inicio"],
                "hora_fim": g["hora_fim"],
                "tolerancia_antes_min": int(g.get("tolerancia_antes_min", 10)),
                "tolerancia_atraso_min": int(g.get("tolerancia_atraso_min", 15)),
                "siga_diario_id": g.get("siga_diario_id"),
                "siga_turma_id": g.get("siga_turma_id"),
                "is_active": bool(g.get("is_active", True)),
            },
        )
        existing_grade_keys.add(key)
        created_grades += 1
    print(
        f"[2/3 grade horária] {created_grades} aulas enviadas "
        f"({len(existing_grade_keys)} aulas totais na nuvem)"
    )

    # 3. Sincronizar Alunos + Reconciliação de Cartões RFID e Responsáveis
    if args.skip_students:
        print("[3/3 alunos] Pulado conforme --skip-students.")
    else:
        cloud_students = client.request("GET", "/api/v1/students") or []
        by_enrollment = {
            s["enrollment_code"].strip().upper(): s for s in cloud_students
        }
        used_cards = {
            (s.get("card_uid") or "").strip().upper()
            for s in cloud_students
            if s.get("card_uid")
        }
        created_students = 0
        updated_cards = 0
        created_guardians = 0

        for st in students_local:
            code_upper = st["enrollment_code"].strip().upper()
            local_card = (st.get("card_uid") or "").strip().upper() or None

            if code_upper in by_enrollment:
                existing_st = by_enrollment[code_upper]
                cloud_card = (existing_st.get("card_uid") or "").strip().upper() or None

                # Reconcilia card_uid caso esteja vazio na nuvem (ou se --sync-existing-cards estiver ativo)
                should_bind = (
                    local_card is not None
                    and local_card not in used_cards
                    and (cloud_card is None or (args.sync_existing_cards and cloud_card != local_card))
                )
                if should_bind:
                    client.request(
                        "PATCH",
                        f"/api/v1/students/{existing_st['id']}",
                        {"card_uid": local_card},
                    )
                    if cloud_card:
                        used_cards.discard(cloud_card)
                    used_cards.add(local_card)
                    updated_cards += 1

                # Reconcilia responsáveis ausentes sem duplicar (chave: nome + telefone)
                existing_g_keys = {
                    (
                        (eg.get("full_name") or "").strip().lower(),
                        (eg.get("phone") or "").strip(),
                    )
                    for eg in (existing_st.get("guardians") or [])
                }
                for gd in st.get("guardians") or []:
                    g_name = (gd.get("full_name") or "").strip()
                    g_phone = (gd.get("phone") or "").strip()
                    if not g_name or not g_phone:
                        continue
                    g_key = (g_name.lower(), g_phone)
                    if g_key in existing_g_keys:
                        continue
                    client.request(
                        "POST",
                        "/api/v1/students/guardians",
                        {
                            "student_id": existing_st["id"],
                            "full_name": g_name,
                            "relationship_type": gd.get("relationship_type") or "Responsável",
                            "phone": g_phone,
                            "email": gd.get("email"),
                            "receive_notifications": bool(
                                gd.get("receive_notifications", True)
                            ),
                        },
                    )
                    existing_g_keys.add(g_key)
                    created_guardians += 1
                continue

            card_to_create = local_card if (local_card and local_card not in used_cards) else None
            created_st = client.request(
                "POST",
                "/api/v1/students",
                {
                    "full_name": st["full_name"],
                    "enrollment_code": st["enrollment_code"],
                    "grade_class": st["grade_class"],
                    "card_uid": card_to_create,
                    "is_active": bool(st.get("is_active", True)),
                    "notify_guardians": bool(st.get("notify_guardians", False)),
                    "notes": st.get("notes"),
                },
            )
            created_students += 1
            if card_to_create:
                used_cards.add(card_to_create)

            for gd in st.get("guardians") or []:
                g_name = (gd.get("full_name") or "").strip()
                g_phone = (gd.get("phone") or "").strip()
                if not g_name or not g_phone:
                    continue
                client.request(
                    "POST",
                    "/api/v1/students/guardians",
                    {
                        "student_id": created_st["id"],
                        "full_name": g_name,
                        "relationship_type": gd.get("relationship_type") or "Responsável",
                        "phone": g_phone,
                        "email": gd.get("email"),
                        "receive_notifications": bool(
                            gd.get("receive_notifications", True)
                        ),
                    },
                )
                created_guardians += 1

        print(
            f"[3/3 alunos] {created_students} novos alunos | "
            f"{updated_cards} cartões reconciliados | "
            f"{created_guardians} responsáveis adicionados."
        )

    print("\nSincronização concluída com sucesso!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

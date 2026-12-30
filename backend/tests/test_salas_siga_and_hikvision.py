import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.models import SigaSyncStatus
from app.workers.siga_sync import process_siga_sync_log


@pytest.fixture
def classroom_device_headers() -> dict[str, str]:
    settings = get_settings()
    return {
        "X-Device-Token": settings.DEFAULT_CLASSROOM_DEVICE_TOKEN,
        "X-Device-Code": settings.DEFAULT_CLASSROOM_DEVICE_ID,
    }


@pytest.mark.asyncio
async def test_14_salas_passive_usb_attendance_schedule_resolution_and_idempotency(
    client: httpx.AsyncClient,
    admin_headers: dict[str, str],
    device_headers: dict[str, str],
    classroom_device_headers: dict[str, str],
):
    """
    Valida a Entrega B (14 Salas de Aula + Grade Horária + Idempotência + Cruzamento Portaria × Salas):
    1. Inicializa as 14 salas padrão (`sala-01` .. `sala-14`).
    2. Cadastra Grade Horária na `sala-08` (`6º Ano EF`, Segunda-feira 07:00–07:50 e 07:50–08:40).
    3. Cadastra alunos do `6º Ano EF` e do `7º Ano EF` com cartões EM4100.
    4. Aluno entra na Portaria às 06:55 -> `/api/v1/salas/resumo` alerta que o aluno está na escola,
       mas ainda sem presença registrada em sala (`missing_in_classroom_alerts`).
    5. Leitura USB HID na `sala-08` às 07:05 -> classifica `PRESENT`, enfileira 1 `SyncSigaLog` e
       remove o alerta de ausência em sala!
    6. Múltiplas leituras na mesma aula:
       - Mesmo `event_id` (retry de rede do `kiosk-sala`) -> `already_processed_event`;
       - Novo toque de cartão às 07:12 na mesma aula -> `already_registered` (sem duplicar `PresencaAula` nem `SyncSigaLog`).
    7. Na 2ª aula (07:50–08:40, tolerância atraso 10 min), leitura às 08:05 -> classifica `LATE`.
    8. Aluno do `7º Ano EF` encostando cartão na aula do `6º Ano EF` -> `CLASS_MISMATCH` (não envia ao SIGA).
    9. Leitura fora de horário de aula (15:30) -> `UNSCHEDULED_SLOT` (auditado, não envia ao SIGA).
    10. Cartão desconhecido em sala -> `UNKNOWN_CARD` e disponível em `/api/v1/students/unknown-cards`.
    """
    # 1. Seed das 14 salas padrão
    seed_resp = await client.post("/api/v1/salas/seed-14", headers=admin_headers)
    assert seed_resp.status_code == 200
    salas = seed_resp.json()
    assert len(salas) == 14
    sala_08 = next(s for s in salas if s["codigo"] == "sala-08")

    # 2. Cadastrar 1ª e 2ª aulas de Segunda-feira (weekday=0 -> 2026-08-24 é Segunda-feira)
    g1_resp = await client.post(
        "/api/v1/salas/grades",
        headers=admin_headers,
        json={
            "sala_id": sala_08["id"],
            "turma": "6º Ano EF",
            "disciplina": "Matemática",
            "professor_nome": "Prof. Marcos",
            "dia_semana": 0,
            "hora_inicio": "07:00:00",
            "hora_fim": "07:50:00",
            "tolerancia_antes_min": 10,
            "tolerancia_atraso_min": 10,
            "siga_diario_id": "DIARIO-1435-MAT-6EF",
            "siga_turma_id": "TURMA-6EF",
        },
    )
    assert g1_resp.status_code == 201

    g2_resp = await client.post(
        "/api/v1/salas/grades",
        headers=admin_headers,
        json={
            "sala_id": sala_08["id"],
            "turma": "6º Ano EF",
            "disciplina": "História",
            "professor_nome": "Prof. Eduardo",
            "dia_semana": 0,
            "hora_inicio": "07:50:00",
            "hora_fim": "08:40:00",
            "tolerancia_antes_min": 5,
            "tolerancia_atraso_min": 10,
            "siga_diario_id": "DIARIO-1435-HIST-6EF",
            "siga_turma_id": "TURMA-6EF",
        },
    )
    assert g2_resp.status_code == 201

    # 3. Cadastrar alunos
    st_6ef = (
        await client.post(
            "/api/v1/students",
            headers=admin_headers,
            json={
                "full_name": "Pedro Henrique Sarom",
                "enrollment_code": "CES-SALA-01",
                "grade_class": "6º Ano EF",
                "card_uid": "0006543210",
            },
        )
    ).json()

    st_7ef = (
        await client.post(
            "/api/v1/students",
            headers=admin_headers,
            json={
                "full_name": "Camila Costa",
                "enrollment_code": "CES-SALA-02",
                "grade_class": "7º Ano EF",
                "card_uid": "0006543211",
            },
        )
    ).json()
    assert st_7ef["id"] > 0

    # 4. Pedro passa na Portaria às 06:55 (Segunda-feira 2026-08-24)
    gate_in = await client.post(
        "/api/v1/ingest/events",
        headers=device_headers,
        json={
            "event_id": "gate-pedro-0655",
            "card_uid": "0006543210",
            "occurred_at": "2026-08-24T06:55:00-03:00",
        },
    )
    assert gate_in.status_code == 200
    assert gate_in.json()["results"][0]["event_type"] == "ENTRY"

    # Resumo das salas deve acusar Pedro na portaria sem leitura em sala
    resumo_before = (
        await client.get("/api/v1/salas/resumo?target_date=2026-08-24", headers=admin_headers)
    ).json()
    assert len(resumo_before["missing_in_classroom_alerts"]) == 1
    assert resumo_before["missing_in_classroom_alerts"][0]["student_id"] == st_6ef["id"]

    # 5. Pedro aproxima o mesmo cartão no leitor USB HID da sala-08 às 07:05 (sem login de professor)
    tap_1 = await client.post(
        "/api/v1/salas/leitura",
        headers=classroom_device_headers,
        json={
            "event_id": "kiosk-s08-001",
            "sala_id": "sala-08",
            "card_uid": "0006543210",
            "timestamp": "2026-08-24T07:05:00-03:00",
        },
    )
    assert tap_1.status_code == 200
    t1_data = tap_1.json()
    assert t1_data["registered"] == 1
    assert t1_data["siga_queued_count"] == 1
    assert t1_data["results"][0]["attendance_status"] == "PRESENT"
    assert t1_data["results"][0]["disciplina"] == "Matemática"

    # Agora o alerta Portaria × Sala deve desaparecer!
    resumo_after = (
        await client.get("/api/v1/salas/resumo?target_date=2026-08-24", headers=admin_headers)
    ).json()
    assert resumo_after["missing_in_classroom_alerts"] == []
    assert resumo_after["presencas_validas_hoje"] == 1

    # 6a. Retry de rede com mesmo event_id -> idempotência de transporte
    tap_retry = await client.post(
        "/api/v1/salas/leitura",
        headers=classroom_device_headers,
        json={
            "event_id": "kiosk-s08-001",
            "sala_id": "sala-08",
            "card_uid": "0006543210",
            "timestamp": "2026-08-24T07:05:00-03:00",
        },
    )
    assert tap_retry.status_code == 200
    assert tap_retry.json()["registered"] == 0
    assert tap_retry.json()["duplicates_skipped"] == 1
    assert tap_retry.json()["results"][0]["result_status"] == "already_processed_event"

    # 6b. Pedro encosta o cartão de novo às 07:12 na mesma aula -> idempotência funcional por aula
    tap_dup_class = await client.post(
        "/api/v1/salas/leitura",
        headers=classroom_device_headers,
        json={
            "event_id": "kiosk-s08-002",
            "sala_id": "sala-08",
            "card_uid": "0006543210",
            "timestamp": "2026-08-24T07:12:00-03:00",
        },
    )
    assert tap_dup_class.status_code == 200
    assert tap_dup_class.json()["registered"] == 0
    assert tap_dup_class.json()["duplicates_skipped"] == 1
    assert tap_dup_class.json()["results"][0]["result_status"] == "already_registered"
    assert tap_dup_class.json()["siga_queued_count"] == 0

    # 7, 8, 9 e 10 em lote offline recuperado pelo kiosk-sala:
    # - 08:05 Pedro na 2ª aula (História, >10min após 07:50 -> LATE)
    # - 08:06 Camila (7º Ano EF) na sala do 6º Ano EF -> CLASS_MISMATCH
    # - 15:30 Pedro fora da grade -> UNSCHEDULED_SLOT
    # - 08:10 Cartão novo desconhecido -> UNKNOWN_CARD
    batch_resp = await client.post(
        "/api/v1/salas/leitura",
        headers=classroom_device_headers,
        json={
            "sala_id": "sala-08",
            "events": [
                {
                    "event_id": "kiosk-batch-late",
                    "card_uid": "0006543210",
                    "timestamp": "2026-08-24T08:05:00-03:00",
                    "is_offline_sync": True,
                },
                {
                    "event_id": "kiosk-batch-mismatch",
                    "card_uid": "0006543211",
                    "timestamp": "2026-08-24T08:06:00-03:00",
                    "is_offline_sync": True,
                },
                {
                    "event_id": "kiosk-batch-unscheduled",
                    "card_uid": "0006543210",
                    "timestamp": "2026-08-24T15:30:00-03:00",
                    "is_offline_sync": True,
                },
                {
                    "event_id": "kiosk-batch-unknown",
                    "card_uid": "FE:DC:BA:99",
                    "timestamp": "2026-08-24T08:10:00-03:00",
                    "is_offline_sync": True,
                },
            ],
        },
    )
    assert batch_resp.status_code == 200
    b_data = batch_resp.json()
    assert b_data["registered"] == 4
    # Apenas a presença LATE válida de Pedro em História entra na fila do SIGA!
    assert b_data["siga_queued_count"] == 1
    statuses_by_id = {r["external_event_id"]: r["attendance_status"] for r in b_data["results"]}
    assert statuses_by_id == {
        "kiosk-batch-late": "LATE",
        "kiosk-batch-mismatch": "CLASS_MISMATCH",
        "kiosk-batch-unscheduled": "UNSCHEDULED_SLOT",
        "kiosk-batch-unknown": "UNKNOWN_CARD",
    }

    unk_cards = (await client.get("/api/v1/students/unknown-cards", headers=admin_headers)).json()
    assert any(c["card_uid"] == "FEDCBA99" for c in unk_cards)


@pytest.mark.asyncio
async def test_siga_activesoft_worker_httpx_csrf_retry_and_idempotency(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    admin_headers: dict[str, str],
    classroom_device_headers: dict[str, str],
):
    """
    Valida a Entrega C (Sincronização Assíncrona com SIGA Activesoft via Celery + httpx):
    1. Extrai token CSRF (`csrfmiddlewaretoken`) na tela de login `/login/` da coordenação.
    2. Na 1ª tentativa, simula queda HTTP 503 no portal `vps12.activesoft.com.br/1435` ->
       status vai para `RETRYING` e levanta erro transitório elegível para backoff exponencial.
    3. Na 2ª tentativa, o portal responde HTTP 200 -> status vai para `SUCCESS` tanto em
       `SyncSigaLog` quanto em `PresencaAula`, enviando cabeçalho `Idempotency-Key` e `X-CSRFToken`.
    4. Uma 3ª chamada acidental para o mesmo `siga_log_id` é 100% ignorada (0 chamadas HTTP extras).
    """
    await client.post("/api/v1/salas/seed-14", headers=admin_headers)
    salas = (await client.get("/api/v1/salas", headers=admin_headers)).json()
    sala_12 = next(s for s in salas if s["codigo"] == "sala-12")

    await client.post(
        "/api/v1/salas/grades",
        headers=admin_headers,
        json={
            "sala_id": sala_12["id"],
            "turma": "1º Ano EM",
            "disciplina": "Física",
            "dia_semana": 1,  # Terça-feira (2026-08-25)
            "hora_inicio": "07:00:00",
            "hora_fim": "07:50:00",
            "siga_diario_id": "1435-FIS-1EM",
            "siga_turma_id": "1EM-A",
        },
    )
    await client.post(
        "/api/v1/students",
        headers=admin_headers,
        json={
            "full_name": "Laura Mendes",
            "enrollment_code": "CES-SIGA-100",
            "grade_class": "1º Ano EM",
            "card_uid": "0008889991",
        },
    )

    leitura_resp = await client.post(
        "/api/v1/salas/leitura",
        headers=classroom_device_headers,
        json={
            "sala_id": "sala-12",
            "card_uid": "0008889991",
            "timestamp": "2026-08-25T07:03:00-03:00",
        },
    )
    assert leitura_resp.status_code == 200
    assert leitura_resp.json()["siga_queued_count"] == 1

    logs = (await client.get("/api/v1/siga/logs", headers=admin_headers)).json()
    assert len(logs) == 1
    log_id = logs[0]["id"]

    live_siga_settings = Settings(
        SIGA_ENABLED=True,
        SIGA_DRY_RUN=False,
        SIGA_BASE_URL="https://vps12.activesoft.com.br/1435",
        SIGA_LOGIN_PATH="/login/",
        SIGA_ATTENDANCE_PATH="/api/diario/frequencia/lancar/",
        SIGA_COORD_USERNAME="coord.sarom",
        SIGA_COORD_PASSWORD="secret-coord-password",
        SIGA_MAX_RETRIES=5,
    )

    attendance_posts: list[httpx.Request] = []
    should_fail_503 = True

    def _mock_siga_portal(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/login/") and request.method == "GET":
            html = '<form><input type="hidden" name="csrfmiddlewaretoken" value="csrf-sarom-1435"></form>'
            return httpx.Response(
                200,
                text=html,
                headers={"Set-Cookie": "csrftoken=csrf-sarom-1435; Path=/"},
            )
        if request.url.path.endswith("/login/") and request.method == "POST":
            body_text = request.content.decode("utf-8")
            assert "coord.sarom" in body_text
            assert "csrf-sarom-1435" in body_text
            return httpx.Response(
                200,
                json={"authenticated": True},
                headers={"Set-Cookie": "sessionid=siga-sess-xyz; Path=/"},
            )
        if request.url.path.endswith("/api/diario/frequencia/lancar/"):
            attendance_posts.append(request)
            if should_fail_503:
                return httpx.Response(503, text="Gateway Timeout no SIGA")
            return httpx.Response(200, json={"ok": True, "diario": "1435-FIS-1EM"})
        return httpx.Response(404)

    mock_transport = httpx.MockTransport(_mock_siga_portal)

    # Tentativa 1: SIGA retorna 503 -> status RETRYING
    log_try1 = await process_siga_sync_log(
        db_session,
        log_id,
        settings=live_siga_settings,
        transport=mock_transport,
        raise_on_retryable=False,
    )
    assert log_try1 is not None
    assert log_try1.status == SigaSyncStatus.RETRYING
    assert log_try1.attempts == 1
    assert log_try1.http_status == 503

    # Tentativa 2: SIGA volta ao ar (HTTP 200) -> status SUCCESS
    should_fail_503 = False
    log_try2 = await process_siga_sync_log(
        db_session,
        log_id,
        settings=live_siga_settings,
        transport=mock_transport,
        raise_on_retryable=True,
    )
    assert log_try2 is not None
    assert log_try2.status == SigaSyncStatus.SUCCESS
    assert log_try2.attempts == 2
    assert log_try2.http_status == 200
    assert len(attendance_posts) == 2
    assert attendance_posts[-1].headers.get("Idempotency-Key") == log_try2.idempotency_key
    assert attendance_posts[-1].headers.get("X-CSRFToken") == "csrf-sarom-1435"

    # Tentativa 3: Reprocessar log já confirmado como SUCCESS -> 0 novas requisições HTTP
    calls_before = len(attendance_posts)
    log_try3 = await process_siga_sync_log(
        db_session,
        log_id,
        settings=live_siga_settings,
        transport=mock_transport,
    )
    assert log_try3 is not None and log_try3.status == SigaSyncStatus.SUCCESS
    assert len(attendance_posts) == calls_before

    presencas = (
        await client.get("/api/v1/salas/presencas?school_date=2026-08-25", headers=admin_headers)
    ).json()
    assert presencas[0]["siga_sync_status"] == "SUCCESS"


@pytest.mark.asyncio
async def test_hikvision_ds_k1t804bef_adapter_and_offline_buffer_ingest(
    client: httpx.AsyncClient,
    admin_headers: dict[str, str],
    device_headers: dict[str, str],
):
    """
    Valida o adaptador `hikvision_isapi` no backend para eventos do terminal
    Hikvision DS-K1T804BEF (tanto evento único `AccessControllerEvent` quanto
    lote `AcsEvent.InfoList` drenado do buffer offline de 100k eventos, filtrando
    eventos de status de porta sem cartão).
    """
    await client.post(
        "/api/v1/students",
        headers=admin_headers,
        json={
            "full_name": "Gabriel Hikvision",
            "enrollment_code": "CES-HIK-01",
            "grade_class": "9º Ano EF",
            "card_uid": "0004445556",
        },
    )

    hik_batch_payload = {
        "AcsEvent": {
            "searchID": "search-ds-k1t804bef",
            "responseStatusStrg": "OK",
            "numOfMatches": 3,
            "InfoList": [
                {
                    "major": 5,
                    "minor": 21,  # Door open status sem cartão -> deve ser ignorado!
                    "time": "2026-08-26T07:00:01-03:00",
                    "serialNo": 9001,
                },
                {
                    "major": 5,
                    "minor": 1,  # Leitura de cartão EM 125 kHz na Entrada
                    "cardNo": "0004445556",
                    "time": "2026-08-26T07:00:00-03:00",
                    "serialNo": 9000,
                    "is_offline_sync": True,
                },
                {
                    "major": 5,
                    "minor": 75,  # Leitura de cartão EM 125 kHz na Saída
                    "cardNo": "0004445556",
                    "time": "2026-08-26T11:50:00-03:00",
                    "serialNo": 9450,
                    "is_offline_sync": True,
                },
            ],
        }
    }

    resp = await client.post(
        "/api/v1/ingest/adapter/hikvision_isapi",
        headers=device_headers,
        json=hik_batch_payload,
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["processed"] == 2
    types = [r["event_type"] for r in data["results"]]
    assert types == ["ENTRY", "EXIT"]


@pytest.mark.asyncio
async def test_active_turma_blocking_manual_override_and_siga_idempotency(
    client: httpx.AsyncClient,
    admin_headers: dict[str, str],
    classroom_device_headers: dict[str, str],
):
    """
    Valida os requisitos do módulo Frequência nas Salas:
    1. Bloqueio explícito de aluno de outra turma (`8º Ano EF` no terminal do `9º Ano EF`):
       não registra presença nem enfileira no SIGA, retornando mensagem clara.
    2. Toggle `allow_other_classes=True` permite exceção pontual.
    3. Troca manual de disciplina (`override_disciplina` + `override_id`) inclui o contexto
       na chave de idempotência do `SyncSigaLog` sem colidir com a disciplina anterior.
    """
    salas = (await client.post("/api/v1/salas/seed-14", headers=admin_headers)).json()
    sala_11 = next(s for s in salas if s["codigo"] == "sala-11")

    await client.post(
        "/api/v1/salas/grades",
        headers=admin_headers,
        json={
            "sala_id": sala_11["id"],
            "turma": "9º Ano EF",
            "disciplina": "Geografia",
            "dia_semana": 2,  # Quarta-feira (2026-08-26)
            "hora_inicio": "07:40:00",
            "hora_fim": "08:40:00",
        },
    )

    await client.post(
        "/api/v1/students",
        headers=admin_headers,
        json={
            "full_name": "João Pedro",
            "enrollment_code": "CES-8EF-01",
            "grade_class": "8º Ano EF",
            "card_uid": "0001112223",
        },
    )
    await client.post(
        "/api/v1/students",
        headers=admin_headers,
        json={
            "full_name": "Ana Beatriz",
            "enrollment_code": "CES-9EF-01",
            "grade_class": "9º Ano EF",
            "card_uid": "0001112224",
        },
    )

    # 1. João Pedro (8º Ano EF) passa no terminal configurado para 9º Ano EF -> bloqueado!
    blocked = await client.post(
        "/api/v1/salas/leitura",
        headers=classroom_device_headers,
        json={
            "sala_id": "sala-11",
            "card_uid": "0001112223",
            "timestamp": "2026-08-26T07:45:00-03:00",
            "active_turma": "9º Ano EF",
            "allow_other_classes": False,
        },
    )
    assert blocked.status_code == 200
    b_res = blocked.json()
    assert b_res["siga_queued_count"] == 0
    assert b_res["results"][0]["attendance_status"] == "CLASS_MISMATCH"
    assert "João Pedro não pertence ao 9º Ano EF — turma cadastrada: 8º Ano EF" in (
        b_res["results"][0]["detail"] or ""
    )

    # 2. Com exceção pontual habilitada (`allow_other_classes=True`), registra presença
    allowed = await client.post(
        "/api/v1/salas/leitura",
        headers=classroom_device_headers,
        json={
            "sala_id": "sala-11",
            "card_uid": "0001112223",
            "timestamp": "2026-08-26T07:46:00-03:00",
            "active_turma": "9º Ano EF",
            "allow_other_classes": True,
        },
    )
    assert allowed.status_code == 200
    assert allowed.json()["results"][0]["attendance_status"] == "PRESENT"
    assert allowed.json()["siga_queued_count"] == 1

    # 3. Ana Beatriz (9º Ano EF) com override manual de disciplina gera chave SIGA distinta
    ov_resp = await client.post(
        "/api/v1/salas/leitura",
        headers=classroom_device_headers,
        json={
            "sala_id": "sala-11",
            "card_uid": "0001112224",
            "timestamp": "2026-08-26T07:47:00-03:00",
            "active_turma": "9º Ano EF",
            "override_disciplina": "Redação (Substituição)",
            "override_id": "sub-20260826-01",
        },
    )
    assert ov_resp.status_code == 200
    assert ov_resp.json()["results"][0]["disciplina"] == "Redação (Substituição)"
    assert ov_resp.json()["siga_queued_count"] == 1

    siga_logs = (await client.get("/api/v1/siga/logs", headers=admin_headers)).json()
    assert any("ov:sub-20260826-01" in lg["idempotency_key"] for lg in siga_logs)


@pytest.mark.asyncio
async def test_sala_vs_diretoria_rbac_and_formatted_xlsx_exports(
    client: httpx.AsyncClient,
    admin_headers: dict[str, str],
    device_headers: dict[str, str],
    classroom_device_headers: dict[str, str],
):
    """
    Valida os 2 perfis de acesso (Diretoria 'admin' vs Sala de Aula 'sala') e as
    duas planilhas Excel formatadas (.xlsx) das salas:
    1. Perfil 'sala' pode consultar salas, grade horária, presenças da aula e lista básica de alunos
       (sem dados de responsáveis nem observações privadas, e sem ver entradas/saídas da portaria).
    2. Perfil 'sala' recebe HTTP 403 em rotas da portaria, relatórios, dashboards, ajustes, SIGA,
       edição de grade e download de planilhas gerenciais.
    3. Perfil 'admin' baixa as duas planilhas formatadas (.xlsx): Chamada das Salas e Frequência por Turma.
    """
    import io
    from openpyxl import load_workbook

    settings = get_settings()

    # Preparar sala, grade, aluno c/ responsável e leituras na portaria + sala
    salas = (await client.post("/api/v1/salas/seed-14", headers=admin_headers)).json()
    sala_08 = next(s for s in salas if s["codigo"] == "sala-08")
    await client.post(
        "/api/v1/salas/grades",
        headers=admin_headers,
        json={
            "sala_id": sala_08["id"],
            "turma": "6º Ano EF",
            "disciplina": "Matemática",
            "dia_semana": 3,  # Quinta-feira (2026-08-27)
            "hora_inicio": "07:00:00",
            "hora_fim": "07:50:00",
        },
    )
    st = (
        await client.post(
            "/api/v1/students",
            headers=admin_headers,
            json={
                "full_name": "Mateus Privacidade",
                "enrollment_code": "CES-RBAC-01",
                "grade_class": "6º Ano EF",
                "card_uid": "0003334445",
                "notes": "Observação médica restrita à diretoria",
            },
        )
    ).json()
    await client.post(
        "/api/v1/students/guardians",
        headers=admin_headers,
        json={
            "student_id": st["id"],
            "full_name": "Mãe do Mateus",
            "relationship_type": "Mãe",
            "phone": "(37) 99999-0000",
        },
    )

    # Mateus passa na portaria às 06:50 (ainda sem passar na sala)
    await client.post(
        "/api/v1/ingest/events",
        headers=device_headers,
        json={
            "event_id": "rbac-gate-01",
            "card_uid": "0003334445",
            "occurred_at": "2026-08-27T06:50:00-03:00",
        },
    )

    # Login com perfil restrito de Sala de Aula
    sala_login = await client.post(
        "/api/v1/auth/login",
        json={
            "email": settings.DEFAULT_CLASSROOM_USER_EMAIL,
            "password": settings.DEFAULT_CLASSROOM_USER_PASSWORD,
        },
    )
    assert sala_login.status_code == 200
    assert sala_login.json()["user"]["role"] == "sala"
    sala_headers = {"Authorization": f"Bearer {sala_login.json()['access_token']}"}

    # 1. Perfil 'sala' PODE ler grade, presenças e lista básica de alunos (sem responsáveis/notas e sem alertas da portaria)
    assert (await client.get("/api/v1/salas", headers=sala_headers)).status_code == 200
    assert (await client.get("/api/v1/salas/grades", headers=sala_headers)).status_code == 200
    assert (
        await client.get("/api/v1/salas/presencas?school_date=2026-08-27", headers=sala_headers)
    ).status_code == 200

    resumo_sala = (
        await client.get("/api/v1/salas/resumo?target_date=2026-08-27", headers=sala_headers)
    ).json()
    assert resumo_sala["missing_in_classroom_alerts"] == []

    resumo_admin = (
        await client.get("/api/v1/salas/resumo?target_date=2026-08-27", headers=admin_headers)
    ).json()
    assert len(resumo_admin["missing_in_classroom_alerts"]) == 1

    st_list_sala = (
        await client.get("/api/v1/students?grade_class=6º Ano EF", headers=sala_headers)
    ).json()
    assert len(st_list_sala) == 1
    assert st_list_sala[0]["guardians"] == []
    assert st_list_sala[0]["notes"] is None

    # 2. Perfil 'sala' é BLOQUEADO (403) em dados da portaria, relatórios, BI, ajustes, SIGA e edição de grade
    for forbidden_get in (
        "/api/v1/dashboard/today",
        "/api/v1/reports/events",
        "/api/v1/analytics/period?granularity=weekly",
        "/api/v1/settings",
        "/api/v1/siga/logs",
        "/api/v1/salas/export-chamada.xlsx?target_date=2026-08-27",
        "/api/v1/salas/export-turmas.xlsx?target_date=2026-08-27",
    ):
        r = await client.get(forbidden_get, headers=sala_headers)
        assert r.status_code == 403, f"Esperado 403 em {forbidden_get}, recebeu {r.status_code}"

    forbidden_post = await client.post(
        "/api/v1/salas/grades",
        headers=sala_headers,
        json={
            "sala_id": sala_08["id"],
            "turma": "6º Ano EF",
            "disciplina": "Tentativa Indevida",
            "dia_semana": 3,
            "hora_inicio": "08:00:00",
            "hora_fim": "08:50:00",
        },
    )
    assert forbidden_post.status_code == 403

    # Registrar leitura na sala usando apenas o JWT da conta 'sala' (sem X-Device-Token no frontend)
    jwt_leitura = await client.post(
        "/api/v1/salas/leitura",
        headers=sala_headers,
        json={
            "sala_id": "sala-08",
            "card_uid": "0003334445",
            "timestamp": "2026-08-27T07:04:00-03:00",
        },
    )
    assert jwt_leitura.status_code == 200, jwt_leitura.text

    chamada_xlsx = await client.get(
        "/api/v1/salas/export-chamada.xlsx?target_date=2026-08-27",
        headers=admin_headers,
    )
    assert chamada_xlsx.status_code == 200
    assert chamada_xlsx.content[:2] == b"PK"
    wb_chamada = load_workbook(io.BytesIO(chamada_xlsx.content))
    assert wb_chamada.sheetnames == ["Chamada das Salas"]
    assert wb_chamada["Chamada das Salas"]["E5"].value == "Mateus Privacidade"

    turmas_xlsx = await client.get(
        "/api/v1/salas/export-turmas.xlsx?target_date=2026-08-27",
        headers=admin_headers,
    )
    assert turmas_xlsx.status_code == 200
    assert turmas_xlsx.content[:2] == b"PK"
    wb_turmas = load_workbook(io.BytesIO(turmas_xlsx.content))
    assert wb_turmas.sheetnames == ["Frequência por Turma"]
    assert wb_turmas["Frequência por Turma"]["A21"].value == "TOTAL DA ESCOLA"

    # Validar Contingência SIGA (.xlsx) filtrada por dia e turma + reenfileiramento
    cont_xlsx = await client.get(
        "/api/v1/siga/export-contingencia.xlsx?target_date=2026-08-27&turma=6º%20Ano%20EF",
        headers=admin_headers,
    )
    assert cont_xlsx.status_code == 200
    assert cont_xlsx.content[:2] == b"PK"
    wb_cont = load_workbook(io.BytesIO(cont_xlsx.content))
    assert wb_cont.sheetnames == ["Contingência SIGA"]
    assert wb_cont["Contingência SIGA"]["G5"].value == "Mateus Privacidade"

    req_resp = await client.post(
        "/api/v1/siga/requeue-failed?target_date=2026-08-27&turma=6º%20Ano%20EF",
        headers=admin_headers,
    )
    assert req_resp.status_code == 200
    assert "requeued" in req_resp.json()


@pytest.mark.asyncio
async def test_out_of_hours_17h_override_disciplina_manual_and_undo_attendance(
    client: httpx.AsyncClient,
    admin_headers: dict[str, str],
    classroom_device_headers: dict[str, str],
):
    """
    Valida a Bancada de Casos Reais de Sala de Aula:
    1. Grade regular matutina cadastrada (07:00–07:50 Português no 1º Ano EM).
    2. Troca manual de disciplina às 07:10 (`override_disciplina="Geografia"`) ->
       listagem `/api/v1/salas/presencas` persiste e retorna `disciplina="Geografia"` (não volta para Português).
    3. Leitura RFID fora do horário regular às 17:05 com `override_disciplina="Física"` ->
       registra `PRESENT` com `disciplina="Física"`, `horario_aula="Extra (17:05)"`, sem puxar a aula das 07:00!
    4. Duplicidade na mesma aula extra (`override_disciplina="Física"`) às 17:08 -> ignorada (`already_registered`),
       enquanto outra disciplina extra às 17:45 (`override_disciplina="Redação"`) via presença manual sem `grade_horaria_id`
       é aceita com `disciplina="Redação"`.
    5. Presença manual fora da grade SEM disciplina -> rejeitada com HTTP 400.
    6. Botão Desfazer (`DELETE /api/v1/salas/presencas/{id}`) -> remove a presença e o log SIGA vinculado,
       permitindo nova leitura limpa do cartão caso necessário.
    """
    await client.post("/api/v1/salas/seed-14", headers=admin_headers)
    salas = (await client.get("/api/v1/salas", headers=admin_headers)).json()
    sala_12 = next(s for s in salas if s["codigo"] == "sala-12")

    # Grade matutina: Segunda-feira (weekday=0 -> 2026-08-24) 07:00–07:50 Português
    gr_resp = await client.post(
        "/api/v1/salas/grades",
        headers=admin_headers,
        json={
            "sala_id": sala_12["id"],
            "turma": "1º Ano EM",
            "disciplina": "Língua Portuguesa",
            "dia_semana": 0,
            "hora_inicio": "07:00:00",
            "hora_fim": "07:50:00",
        },
    )
    assert gr_resp.status_code == 201

    st = (
        await client.post(
            "/api/v1/students",
            headers=admin_headers,
            json={
                "full_name": "Gabriel Contraturno",
                "enrollment_code": "CES-17H-01",
                "grade_class": "1º Ano EM",
                "card_uid": "0007771705",
            },
        )
    ).json()

    # 1. Substituição às 07:10 (grade dizia Língua Portuguesa, professor selecionou Geografia)
    morning_override = await client.post(
        "/api/v1/salas/leitura",
        headers=classroom_device_headers,
        json={
            "event_id": "evt-morning-geog",
            "sala_id": "sala-12",
            "card_uid": "0007771705",
            "timestamp": "2026-08-24T07:10:00-03:00",
            "active_turma": "1º Ano EM",
            "override_disciplina": "Geografia",
        },
    )
    assert morning_override.status_code == 200
    assert morning_override.json()["results"][0]["disciplina"] == "Geografia"

    # 2. Aula no contraturno às 17:05 com matéria escolhida manualmente ("Física")
    afternoon_extra = await client.post(
        "/api/v1/salas/leitura",
        headers=classroom_device_headers,
        json={
            "event_id": "evt-17h-fisica",
            "sala_id": "sala-12",
            "card_uid": "0007771705",
            "timestamp": "2026-08-24T17:05:00-03:00",
            "active_turma": "1º Ano EM",
            "override_disciplina": "Física",
        },
    )
    assert afternoon_extra.status_code == 200
    extra_res = afternoon_extra.json()
    assert extra_res["registered"] == 1
    assert extra_res["siga_queued_count"] == 0  # Sem grade_horaria_id no contraturno -> fica na planilha/chamada local
    assert extra_res["results"][0]["attendance_status"] == "PRESENT"
    assert extra_res["results"][0]["disciplina"] == "Física"
    extra_presenca_id = extra_res["results"][0]["presenca_id"]

    # Toque repetido às 17:08 na mesma aula extra de Física -> não duplica
    afternoon_dup = await client.post(
        "/api/v1/salas/leitura",
        headers=classroom_device_headers,
        json={
            "event_id": "evt-17h-fisica-dup",
            "sala_id": "sala-12",
            "card_uid": "0007771705",
            "timestamp": "2026-08-24T17:08:00-03:00",
            "active_turma": "1º Ano EM",
            "override_disciplina": "Física",
        },
    )
    assert afternoon_dup.status_code == 200
    assert afternoon_dup.json()["registered"] == 0
    assert afternoon_dup.json()["results"][0]["result_status"] == "already_registered"

    # 3. Verificar serialização real na listagem GET /api/v1/salas/presencas
    pres_list = (
        await client.get(
            "/api/v1/salas/presencas?target_date=2026-08-24&turma=1º%20Ano%20EM",
            headers=admin_headers,
        )
    ).json()
    by_id = {p["id"]: p for p in pres_list}
    assert by_id[extra_presenca_id]["disciplina"] == "Física"
    assert by_id[extra_presenca_id]["horario_aula"] == "Extra (17:05)"
    assert any(p["disciplina"] == "Geografia" and p["horario_aula"] == "07:00–07:50" for p in pres_list)
    assert not any(p["disciplina"] == "Língua Portuguesa" for p in pres_list)

    # 4. Presença Manual fora do horário (grade_horaria_id=None):
    # - Sem disciplina -> 400
    bad_manual = await client.post(
        "/api/v1/salas/presencas/manual",
        headers=admin_headers,
        json={
            "sala_id": sala_12["id"],
            "grade_horaria_id": None,
            "student_id": st["id"],
            "active_turma": "1º Ano EM",
            "observacao": "Tentativa sem matéria",
        },
    )
    assert bad_manual.status_code == 400

    # - Com override_disciplina="Redação" -> 201 com disciplina Redação (não puxa Português das 07:00!)
    ok_manual = await client.post(
        "/api/v1/salas/presencas/manual",
        headers=admin_headers,
        json={
            "sala_id": sala_12["id"],
            "grade_horaria_id": None,
            "student_id": st["id"],
            "active_turma": "1º Ano EM",
            "override_disciplina": "Redação",
            "observacao": "Oficina de Redação 17h30",
        },
    )
    assert ok_manual.status_code == 201
    manual_item = ok_manual.json()
    assert manual_item["disciplina"] == "Redação"
    assert manual_item["status"] == "PRESENT"
    assert manual_item["horario_aula"].startswith("Extra (")

    # 5. Desfazer presença (`DELETE /api/v1/salas/presencas/{id}`):
    # - Desfaz primeiro a aula da manhã (que possui log vinculado no SyncSigaLog)
    morning_presenca_id = morning_override.json()["results"][0]["presenca_id"]
    siga_before_undo = (await client.get("/api/v1/siga/logs", headers=admin_headers)).json()
    assert any(log["presenca_aula_id"] == morning_presenca_id for log in siga_before_undo)

    undo_morning = await client.delete(
        f"/api/v1/salas/presencas/{morning_presenca_id}",
        headers=admin_headers,
    )
    assert undo_morning.status_code == 204
    siga_after_undo = (await client.get("/api/v1/siga/logs", headers=admin_headers)).json()
    assert all(log["presenca_aula_id"] != morning_presenca_id for log in siga_after_undo)

    # - Desfaz também a aula extra das 17:05 e confirma que pode ser lida novamente
    undo_resp = await client.delete(
        f"/api/v1/salas/presencas/{extra_presenca_id}",
        headers=admin_headers,
    )
    assert undo_resp.status_code == 204

    pres_after_undo = (
        await client.get(
            "/api/v1/salas/presencas?target_date=2026-08-24&turma=1º%20Ano%20EM",
            headers=admin_headers,
        )
    ).json()
    assert all(p["id"] not in (extra_presenca_id, morning_presenca_id) for p in pres_after_undo)

    re_scan = await client.post(
        "/api/v1/salas/leitura",
        headers=classroom_device_headers,
        json={
            "event_id": "evt-17h-fisica-rescan",
            "sala_id": "sala-12",
            "card_uid": "0007771705",
            "timestamp": "2026-08-24T17:12:00-03:00",
            "active_turma": "1º Ano EM",
            "override_disciplina": "Física",
        },
    )
    assert re_scan.status_code == 200
    assert re_scan.json()["registered"] == 1


@pytest.mark.asyncio
async def test_approved_day_to_day_school_operations_suite(
    client: httpx.AsyncClient,
    admin_headers: dict[str, str],
    device_headers: dict[str, str],
    classroom_device_headers: dict[str, str],
):
    """
    Valida todos os itens operacionais aprovados para o dia a dia da CES Sarom:
    - Item 1: Fechamento automático de entradas em aberto às 19h (`auto_closed=True`).
    - Item 4: Saída antecipada autorizada (`authorized_by`) liberando bloqueio anti-engano.
    - Item 5: Alerta de aula encerrada sem chamada (`classes_without_attendance`, apenas após `hora_fim`).
    - Item 6: Chamada repetida (`repeat_slots=1` / `-1`) replicando para os horários seguintes da turma.
    - Item 9: Informática e Artes indo automaticamente para as salas especiais na Grade e na Chamada;
              História na Sala de Informática ficando como observação; GoMaker aceitando multiturmas.
    - Item 11: Associação editável de professor titular por turma/disciplina + observação automática
               quando há professor substituto.
    - Item 15: PDF de Fechamento Diário por Turma (`/api/v1/reports/closing-pdf`) gerado e persistido.
    - Item 16: Relógio do PC da sala errado (> 2 min em leitura online) corrigido pelo horário do servidor.
    - Item 17: Lista de alunos com 3 ou mais esquecimentos de cartão em 30 dias (`/api/v1/analytics/frequent-forgot-cards`).
    """
    await client.post("/api/v1/salas/seed-14", headers=admin_headers)
    salas = (await client.get("/api/v1/salas", headers=admin_headers)).json()
    sala_09 = next(s for s in salas if s["codigo"] == "sala-09")  # 7º Ano EF

    # 1. Cadastrar horários de Segunda-feira (weekday=0 -> 2026-08-17):
    # - 07:00–07:50 Geografia (sala-09)
    # - 07:50–08:40 História (sala-09)
    # - 08:40–09:30 Informática (passando sala-09, deve ir AUTOMATICAMENTE para sala-informatica!)
    # - 09:45–10:35 Artes (passando sala-09, deve ir AUTOMATICAMENTE para sala-artes!)
    await client.put(
        "/api/v1/salas/professores",
        headers=admin_headers,
        json={
            "turma": "7º Ano EF",
            "disciplina": "Geografia",
            "professor_nome": "Prof. Roberto",
            "apply_to_grades": True,
        },
    )

    g_geo = (
        await client.post(
            "/api/v1/salas/grades",
            headers=admin_headers,
            json={
                "sala_id": sala_09["id"],
                "turma": "7º Ano EF",
                "disciplina": "Geografia",
                "dia_semana": 0,
                "hora_inicio": "07:00:00",
                "hora_fim": "07:50:00",
            },
        )
    ).json()
    # Professor titular foi puxado automaticamente da associação!
    assert g_geo["professor_nome"] == "Prof. Roberto"

    await client.post(
        "/api/v1/salas/grades",
        headers=admin_headers,
        json={
            "sala_id": sala_09["id"],
            "turma": "7º Ano EF",
            "disciplina": "História",
            "professor_nome": "Prof. Eduardo",
            "dia_semana": 0,
            "hora_inicio": "07:50:00",
            "hora_fim": "08:40:00",
        },
    )

    g_info = (
        await client.post(
            "/api/v1/salas/grades",
            headers=admin_headers,
            json={
                "sala_id": sala_09["id"],
                "turma": "7º Ano EF",
                "disciplina": "Informática",
                "dia_semana": 0,
                "hora_inicio": "08:40:00",
                "hora_fim": "09:30:00",
            },
        )
    ).json()
    assert g_info["sala_codigo"] == "sala-informatica"

    g_artes = (
        await client.post(
            "/api/v1/salas/grades",
            headers=admin_headers,
            json={
                "sala_id": sala_09["id"],
                "turma": "7º Ano EF",
                "disciplina": "Artes",
                "dia_semana": 0,
                "hora_inicio": "09:45:00",
                "hora_fim": "10:35:00",
            },
        )
    ).json()
    assert g_artes["sala_codigo"] == "sala-artes"

    # Cadastrar 2 alunos (7º Ano EF e 9º Ano EF)
    st_7 = (
        await client.post(
            "/api/v1/students",
            headers=admin_headers,
            json={
                "full_name": "Mariana Setimo",
                "enrollment_code": "CES-DAY-07",
                "grade_class": "7º Ano EF",
                "card_uid": "0009070001",
            },
        )
    ).json()
    g_resp = await client.post(
        "/api/v1/students/guardians",
        headers=admin_headers,
        json={
            "student_id": st_7["id"],
            "full_name": "Paula Setimo",
            "relationship_type": "Mãe",
            "phone": "37999990007",
        },
    )
    assert g_resp.status_code == 201

    st_9 = (
        await client.post(
            "/api/v1/students",
            headers=admin_headers,
            json={
                "full_name": "Lucas Nono",
                "enrollment_code": "CES-DAY-09",
                "grade_class": "9º Ano EF",
                "card_uid": "0009090002",
            },
        )
    ).json()

    # Item 5: Como 2026-08-17 é data passada, antes de qualquer chamada todas as 4 aulas aparecem vencidas
    resumo_init = (
        await client.get("/api/v1/salas/resumo?target_date=2026-08-17", headers=admin_headers)
    ).json()
    assert len(resumo_init["classes_without_attendance"]) == 4

    # Item 6 + Item 11 + Item 9:
    # Mariana passa o cartão às 07:05 (em lote offline para preservar data histórica 2026-08-17),
    # com professor substituto ("Profª. Carla"), aula realizada na Sala de Informática,
    # e `repeat_slots=1` (vale também para a 2ª aula das 07:50 História)!
    scan_rep = await client.post(
        "/api/v1/salas/leitura",
        headers=classroom_device_headers,
        json={
            "sala_id": "sala-09",
            "card_uid": "0009070001",
            "timestamp": "2026-08-17T07:05:00-03:00",
            "is_offline_sync": True,
            "active_turma": "7º Ano EF",
            "repeat_slots": 1,
            "local_aula": "sala-informatica",
            "substitute_teacher": "Profª. Carla",
        },
    )
    assert scan_rep.status_code == 200, scan_rep.text
    sr_item = scan_rep.json()["results"][0]
    assert sr_item["attendance_status"] == "PRESENT"
    assert sr_item["replicated_slots"] == 1

    pres_7 = (
        await client.get(
            "/api/v1/salas/presencas?target_date=2026-08-17&turma=7º%20Ano%20EF",
            headers=admin_headers,
        )
    ).json()
    assert len(pres_7) == 2
    p_geo = next(p for p in pres_7 if p["disciplina"] == "Geografia")
    assert "Aula realizada na Sala de Informática" in (p_geo["observacao"] or "")
    assert "Professor(a) Prof. Roberto não estava presente; aula conduzida por Profª. Carla" in (
        p_geo["observacao"] or ""
    )
    p_hist = next(p for p in pres_7 if p["disciplina"] == "História")
    assert "Chamada repetida" in (p_hist["observacao"] or "")

    # Item 9 (GoMaker multiturma): Lucas (9º Ano EF) passa o cartão num terminal do 7º Ano EF em modo GoMaker
    scan_gomaker = await client.post(
        "/api/v1/salas/leitura",
        headers=classroom_device_headers,
        json={
            "sala_id": "sala-09",
            "card_uid": "0009090002",
            "timestamp": "2026-08-17T10:00:00-03:00",
            "is_offline_sync": True,
            "active_turma": "7º Ano EF",
            "local_aula": "gomaker",
        },
    )
    assert scan_gomaker.status_code == 200
    gm_res = scan_gomaker.json()["results"][0]
    assert gm_res["attendance_status"] == "PRESENT"
    assert gm_res["disciplina"] == "Atividade GoMaker"

    # Item 16: Relógio do PC da sala atrasado em 25 minutos numa leitura ONLINE (`is_offline_sync=False`)
    from datetime import UTC, datetime, timedelta

    skewed_ts = (datetime.now(UTC) - timedelta(minutes=25)).isoformat()
    scan_skew = await client.post(
        "/api/v1/salas/leitura",
        headers=classroom_device_headers,
        json={
            "sala_id": "sala-09",
            "card_uid": "0009070001",
            "timestamp": skewed_ts,
            "is_offline_sync": False,
            "active_turma": "7º Ano EF",
            "override_disciplina": "Revisão Relógio",
        },
    )
    assert scan_skew.status_code == 200
    skew_occ = datetime.fromisoformat(scan_skew.json()["results"][0]["occurred_at"])
    assert abs((datetime.now(UTC) - skew_occ).total_seconds()) < 30

    # Item 4: Saída antecipada autorizada na Portaria liberando `BLOCKED_EARLY_EXIT`
    await client.post(
        "/api/v1/ingest/events",
        headers=device_headers,
        json={
            "event_id": "gate-mari-0700",
            "card_uid": "0009070001",
            "occurred_at": "2026-08-17T07:00:00-03:00",
        },
    )
    blocked_tap = await client.post(
        "/api/v1/ingest/events",
        headers=device_headers,
        json={
            "event_id": "gate-mari-0706",
            "card_uid": "0009070001",
            "occurred_at": "2026-08-17T07:06:00-03:00",
        },
    )
    assert blocked_tap.json()["results"][0]["event_type"] == "BLOCKED_EARLY_EXIT"

    ev_list = (
        await client.get(
            "/api/v1/reports/events?start_date=2026-08-17&end_date=2026-08-17",
            headers=admin_headers,
        )
    ).json()["items"]
    blocked_ev_id = next(e["id"] for e in ev_list if e["external_event_id"] == "gate-mari-0706")

    auth_exit_resp = await client.patch(
        f"/api/v1/events/{blocked_ev_id}/operator-action",
        headers=admin_headers,
        json={
            "authorized_by": "Mãe Paula Setimo",
            "observation": "Consulta odontológica",
        },
    )
    assert auth_exit_resp.status_code == 200
    assert auth_exit_resp.json()["event_type"] == "EXIT"
    assert auth_exit_resp.json()["authorized_by"] == "Mãe Paula Setimo"

    # Item 1: Lucas entra às 07:02 e não passa cartão na saída -> fechamento das 19h encerra com `auto_closed=True`
    await client.post(
        "/api/v1/ingest/events",
        headers=device_headers,
        json={
            "event_id": "gate-lucas-0702",
            "card_uid": "0009090002",
            "occurred_at": "2026-08-17T07:02:00-03:00",
        },
    )
    close_resp = await client.post(
        "/api/v1/portaria/close-day?target_date=2026-08-17",
        headers=admin_headers,
    )
    assert close_resp.status_code == 200
    assert close_resp.json()["closed_count"] == 1
    # Rodar uma 2ª vez é idempotente (0 novos fechamentos)
    close_again = await client.post(
        "/api/v1/portaria/close-day?target_date=2026-08-17",
        headers=admin_headers,
    )
    assert close_again.json()["closed_count"] == 0

    # Item 15: Gerar e baixar o PDF de Fechamento Diário por Turma
    pdf_resp = await client.get(
        "/api/v1/reports/closing-pdf?target_date=2026-08-17",
        headers=admin_headers,
    )
    assert pdf_resp.status_code == 200
    assert pdf_resp.content.startswith(b"%PDF")

    # Item 17: Mariana esquece o cartão em 3 dias distintos no mês -> aparece na lista de alerta com telefone da mãe
    for day_str in ("2026-08-18", "2026-08-19", "2026-08-20"):
        r_man = await client.post(
            "/api/v1/events/manual",
            headers=admin_headers,
            json={
                "student_id": st_7["id"],
                "occurred_at": f"{day_str}T07:05:00-03:00",
                "forced_direction": "ENTRY",
                "reason": "Esqueceu o cartão em casa",
            },
        )
        assert r_man.status_code == 200

    forgot_list = (
        await client.get(
            "/api/v1/analytics/frequent-forgot-cards?reference_date=2026-08-25&days=30&min_occurrences=3",
            headers=admin_headers,
        )
    ).json()
    assert len(forgot_list) == 1
    assert forgot_list[0]["student_id"] == st_7["id"]
    assert forgot_list[0]["days_count"] == 3
    assert forgot_list[0]["guardians"][0]["phone"] == "37999990007"



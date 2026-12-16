import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Device
from app.services.device_client import DeviceClient
from app.services.notification_service import deliver_event_notifications


@pytest.mark.asyncio
async def test_out_of_order_offline_recovery_and_idempotency(
    client: httpx.AsyncClient,
    admin_headers: dict[str, str],
    device_headers: dict[str, str],
):
    """
    Valida o cenário crítico de resiliência offline descrito na arquitetura:
    1. Cadastra aluno Lucas com cartão EM4100 '0005432198'.
    2. Internet caiu às 07:05; voltou antes das 11:45.
    3. Leitura ao vivo das 11:45 chega PRIMEIRO -> provisoriamente classificada como ENTRY.
    4. Lote offline atrasado chega às 11:47 contendo a leitura original das 07:10 e um ruído às 07:10:15.
    5. O motor deve inserir 07:10 como ENTRY, 07:10:15 como DUPLICATE, e RECALCULAR 11:45 para EXIT!
    6. Reenviar o mesmo lote offline deve ser 100% idempotente (0 novos processados).
    """
    create_resp = await client.post(
        "/api/v1/students",
        headers=admin_headers,
        json={
            "full_name": "Lucas Gabriel Oliveira",
            "enrollment_code": "CES-TEST-01",
            "grade_class": "6º Ano A",
            "card_uid": "0005432198",
            "is_active": True,
        },
    )
    assert create_resp.status_code == 201
    student = create_resp.json()
    assert student["card_uid"] == "0052E386"

    # Passo 1: Leitura das 11:45 chega primeiro ao vivo
    live_1145 = await client.post(
        "/api/v1/ingest/events",
        headers=device_headers,
        json={
            "event_id": "evt-live-1145",
            "card_uid": "00:52:E3:86",  # formato hex equivalente ao mesmo cartão!
            "occurred_at": "2026-08-20T11:45:00-03:00",
        },
    )
    assert live_1145.status_code == 200
    assert live_1145.json()["results"][0]["event_type"] == "ENTRY"

    # Dashboard na data 2026-08-20 deve mostrar Lucas DENTRO da escola por enquanto
    dash_before = await client.get(
        "/api/v1/dashboard/today?target_date=2026-08-20", headers=admin_headers
    )
    assert dash_before.status_code == 200
    assert dash_before.json()["currently_inside_count"] == 1

    # Passo 2: Chega lote offline retroativo (07:10:00 e ruído 07:10:15)
    offline_batch = await client.post(
        "/api/v1/ingest/events",
        headers=device_headers,
        json={
            "events": [
                {
                    "event_id": "evt-offline-0710-noise",
                    "card_uid": "0005432198",
                    "occurred_at": "2026-08-20T07:10:15-03:00",
                    "is_offline_sync": True,
                },
                {
                    "event_id": "evt-offline-0710",
                    "card_uid": "0005432198",
                    "occurred_at": "2026-08-20T07:10:00-03:00",
                    "is_offline_sync": True,
                },
            ]
        },
    )
    assert offline_batch.status_code == 200
    batch_data = offline_batch.json()
    assert batch_data["processed"] == 2
    assert batch_data["recalculated_days"] == 1

    # Passo 3: Reenviar exatamente o mesmo lote -> Idempotência total
    replay_batch = await client.post(
        "/api/v1/ingest/events",
        headers=device_headers,
        json={
            "events": [
                {
                    "event_id": "evt-offline-0710",
                    "card_uid": "0005432198",
                    "occurred_at": "2026-08-20T07:10:00-03:00",
                    "is_offline_sync": True,
                },
                {
                    "event_id": "evt-live-1145",
                    "card_uid": "0005432198",
                    "occurred_at": "2026-08-20T11:45:00-03:00",
                },
            ]
        },
    )
    assert replay_batch.status_code == 200
    assert replay_batch.json()["processed"] == 0
    assert replay_batch.json()["duplicates_idempotent"] == 2

    # Passo 4: Conferir Dashboard e Relatório consolidado do dia 2026-08-20
    dash_after = await client.get(
        "/api/v1/dashboard/today?target_date=2026-08-20", headers=admin_headers
    )
    assert dash_after.status_code == 200
    summary = dash_after.json()
    assert summary["entries_today"] == 1
    assert summary["exits_today"] == 1
    assert summary["duplicates_today"] == 1
    assert summary["currently_inside_count"] == 0  # Lucas já saiu às 11:45!

    report = await client.get(
        "/api/v1/reports/events?start_date=2026-08-20&end_date=2026-08-20",
        headers=admin_headers,
    )
    assert report.status_code == 200
    events_by_ext = {item["external_event_id"]: item for item in report.json()["items"]}
    assert events_by_ext["evt-offline-0710"]["event_type"] == "ENTRY"
    assert events_by_ext["evt-offline-0710-noise"]["event_type"] == "DUPLICATE"
    assert events_by_ext["evt-live-1145"]["event_type"] == "EXIT"
    assert events_by_ext["evt-live-1145"]["recalculated"] is True


@pytest.mark.asyncio
async def test_unknown_card_capture_csv_import_and_spreadsheet_exports(
    client: httpx.AsyncClient,
    admin_headers: dict[str, str],
    device_headers: dict[str, str],
):
    # 1. Passar cartão desconhecido na portaria
    unk_ingest = await client.post(
        "/api/v1/ingest/events",
        headers=device_headers,
        json={"card_uid": "AA:BB:CC:11", "occurred_at": "2026-08-21T07:05:00-03:00"},
    )
    assert unk_ingest.status_code == 200
    assert unk_ingest.json()["results"][0]["event_type"] == "UNKNOWN_CARD"

    # 2. Listar cartões recém-lidos não associados
    unk_list = await client.get("/api/v1/students/unknown-cards", headers=admin_headers)
    assert unk_list.status_code == 200
    assert len(unk_list.json()) == 1
    captured_uid = unk_list.json()[0]["card_uid"]
    assert captured_uid == "AABBCC11"

    # 3. Importar alunos em lote via CSV
    csv_content = (
        "nome;matricula;turma;cartao;responsavel;telefone\n"
        "Mariana Silva;CES-CSV-01;7º Ano B;; Paula Silva;(37) 99888-1122\n"
        "Rafael Souza;CES-CSV-02;8º Ano A;0009876543; Marcos Souza;(37) 99888-3344\n"
    )
    import_resp = await client.post(
        "/api/v1/students/import-csv",
        headers=admin_headers,
        files={"file": ("alunos.csv", csv_content.encode("utf-8"), "text/csv")},
    )
    assert import_resp.status_code == 200
    assert import_resp.json()["created"] == 2
    assert import_resp.json()["errors"] == []

    # 4. Vincular o cartão recém-capturado 'AABBCC11' à aluna Mariana Silva
    students_resp = await client.get(
        "/api/v1/students?search=CES-CSV-01", headers=admin_headers
    )
    mariana_id = students_resp.json()[0]["id"]

    bind_resp = await client.post(
        f"/api/v1/students/{mariana_id}/bind-card",
        headers=admin_headers,
        json={"card_uid": captured_uid},
    )
    assert bind_resp.status_code == 200
    assert bind_resp.json()["card_uid"] == "AABBCC11"

    # Cartão desconhecido agora deve constar como resolvido (lista unresolved vazia)
    unk_after = await client.get("/api/v1/students/unknown-cards", headers=admin_headers)
    assert unk_after.json() == []

    # 5. Nova leitura de Mariana agora registra ENTRY normalmente
    entry_resp = await client.post(
        "/api/v1/ingest/events",
        headers=device_headers,
        json={"card_uid": "AABBCC11", "occurred_at": "2026-08-21T07:08:00-03:00"},
    )
    assert entry_resp.json()["results"][0]["event_type"] == "ENTRY"
    assert entry_resp.json()["results"][0]["student_name"] == "Mariana Silva"

    # 6. Exportar relatórios CSV e XLSX
    csv_exp = await client.get(
        "/api/v1/reports/export?format=csv&start_date=2026-08-21&end_date=2026-08-21",
        headers=admin_headers,
    )
    assert csv_exp.status_code == 200
    assert "Mariana Silva" in csv_exp.text

    xlsx_exp = await client.get(
        "/api/v1/reports/export?format=xlsx&start_date=2026-08-21&end_date=2026-08-21",
        headers=admin_headers,
    )
    assert xlsx_exp.status_code == 200
    # Assinatura ZIP/OOXML PK\x03\x04
    assert xlsx_exp.content[:2] == b"PK"


@pytest.mark.asyncio
async def test_webhook_notifications_and_device_pull_client(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    admin_headers: dict[str, str],
    device_headers: dict[str, str],
):
    # 1. Habilitar notificações e configurar webhook + segredo HMAC
    settings_resp = await client.patch(
        "/api/v1/settings",
        headers=admin_headers,
        json={
            "notifications_enabled": True,
            "webhook_url": "https://webhook.escola.test/notify",
            "webhook_secret": "segredo-sarom-hmac",
        },
    )
    assert settings_resp.status_code == 200

    # 2. Criar aluna com notificações ativas e responsável cadastrado
    st_resp = await client.post(
        "/api/v1/students",
        headers=admin_headers,
        json={
            "full_name": "Beatriz Canastra",
            "enrollment_code": "CES-NOTIF-01",
            "grade_class": "5º Ano A",
            "card_uid": "0x11223344",
            "notify_guardians": True,
        },
    )
    st_id = st_resp.json()["id"]

    g_resp = await client.post(
        "/api/v1/students/guardians",
        headers=admin_headers,
        json={
            "student_id": st_id,
            "full_name": "Cláudia Canastra",
            "relationship_type": "Mãe",
            "phone": "+5537999001122",
            "receive_notifications": True,
        },
    )
    assert g_resp.status_code == 201

    # 3. Registrar leitura de entrada
    ing_resp = await client.post(
        "/api/v1/ingest/events",
        headers=device_headers,
        json={
            "event_id": "evt-notif-1",
            "card_uid": "0x11223344",
            "occurred_at": "2026-08-22T07:15:00-03:00",
        },
    )
    assert ing_resp.status_code == 200

    # Obter ID interno do evento para testar entrega via MockTransport HTTPX
    ev_list = await client.get(
        "/api/v1/reports/events?start_date=2026-08-22&end_date=2026-08-22",
        headers=admin_headers,
    )
    access_event_id = ev_list.json()["items"][0]["id"]

    captured_requests: list[httpx.Request] = []

    def _mock_webhook_handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append(request)
        return httpx.Response(200, json={"delivered": True})

    sent = await deliver_event_notifications(
        db_session,
        access_event_id=access_event_id,
        transport=httpx.MockTransport(_mock_webhook_handler),
    )
    assert sent == 1
    assert len(captured_requests) == 1
    assert "X-CES-Signature" in captured_requests[0].headers

    logs_resp = await client.get("/api/v1/settings/notification-logs", headers=admin_headers)
    assert logs_resp.status_code == 200
    assert logs_resp.json()[0]["status"] == "SENT"

    # 4. Testar DeviceClient Pull Sync com MockTransport agnóstico
    def _mock_reader_pull(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "events": [
                    {
                        "event_id": "pull-evt-01",
                        "card_uid": "0x11223344",
                        "occurred_at": "2026-08-22T11:50:00-03:00",
                    }
                ]
            },
        )

    mock_device = Device(
        device_code="totem-pull-01",
        name="Totem Pull LAN",
        adapter_type="generic_webhook",
        api_token_hash="dummy",
        endpoint_url="http://192.168.1.50:8080",
        pull_auth_token="pull-secret",
    )
    dev_client = DeviceClient()
    pulled_events = await dev_client.fetch_pending_events(
        mock_device,
        transport=httpx.MockTransport(_mock_reader_pull),
    )
    assert len(pulled_events) == 1
    assert pulled_events[0].external_event_id == "pull-evt-01"
    assert pulled_events[0].is_offline_sync is True


@pytest.mark.asyncio
async def test_security_rejects_unauthenticated_requests(client: httpx.AsyncClient):
    unauth_dash = await client.get("/api/v1/dashboard/today")
    assert unauth_dash.status_code == 401

    unauth_ingest = await client.post(
        "/api/v1/ingest/events",
        json={"card_uid": "0005432198"},
    )
    assert unauth_ingest.status_code == 401

    bad_token_ingest = await client.post(
        "/api/v1/ingest/events",
        headers={"X-Device-Token": "wrong-token"},
        json={"card_uid": "0005432198"},
    )
    assert bad_token_ingest.status_code == 401


@pytest.mark.asyncio
async def test_early_exit_lock_one_click_ignore_and_forgot_card_lookup(
    client: httpx.AsyncClient,
    admin_headers: dict[str, str],
    device_headers: dict[str, str],
):
    """
    Valida os 3 recursos operacionais solicitados:
    1. Aluno entra às 07:00 e passa o cartão por engano às 07:05 -> bloqueado automaticamente
       como BLOCKED_EARLY_EXIT (janela padrão de 20 min), mantendo-o PRESENTE!
    2. Aluno passa o cartão de brincadeira no recreio às 09:30 -> vira EXIT, mas o porteiro clica em
       1 botão "Ignorar leitura por engano" -> vira IGNORED_BY_OPERATOR e a saída real das 11:40
       é recalculada automaticamente como EXIT!
    3. Aluno que esqueceu o cartão em casa é localizado pelo nome em /api/v1/portaria/quick-lookup
       e registrado nominalmente com observação, aparecendo nos gráficos e observações do Dashboard.
    """
    st1 = (
        await client.post(
            "/api/v1/students",
            headers=admin_headers,
            json={
                "full_name": "Enzo Canastra",
                "enrollment_code": "CES-LOCK-01",
                "grade_class": "6º Ano A",
                "card_uid": "0007771111",
            },
        )
    ).json()

    st2_no_card = (
        await client.post(
            "/api/v1/students",
            headers=admin_headers,
            json={
                "full_name": "Valentina Serra",
                "enrollment_code": "CES-NOCARD-02",
                "grade_class": "7º Ano A",
                "card_uid": None,
            },
        )
    ).json()

    # 1. Enzo passa às 07:00 (ENTRY) e 5 min depois às 07:05 por engano (BLOCKED_EARLY_EXIT)
    r_0700 = await client.post(
        "/api/v1/ingest/events",
        headers=device_headers,
        json={"event_id": "enzo-0700", "card_uid": "0007771111", "occurred_at": "2026-09-10T07:00:00-03:00"},
    )
    assert r_0700.json()["results"][0]["event_type"] == "ENTRY"

    r_0705 = await client.post(
        "/api/v1/ingest/events",
        headers=device_headers,
        json={"event_id": "enzo-0705", "card_uid": "0007771111", "occurred_at": "2026-09-10T07:05:00-03:00"},
    )
    assert r_0705.json()["results"][0]["event_type"] == "BLOCKED_EARLY_EXIT"

    # Enzo continua DENTRO da escola!
    dash_mid = (
        await client.get("/api/v1/dashboard/today?target_date=2026-09-10", headers=admin_headers)
    ).json()
    assert dash_mid["currently_inside_count"] == 1
    assert dash_mid["blocked_early_exits_today"] == 1

    # 2. No recreio às 09:30 Enzo encosta o cartão por brincadeira (>20min -> EXIT)
    #    e às 11:40 vai embora de verdade (que viraria ENTRY antes da correção de 1 clique)
    await client.post(
        "/api/v1/ingest/events",
        headers=device_headers,
        json={"event_id": "enzo-0930-mistake", "card_uid": "0007771111", "occurred_at": "2026-09-10T09:30:00-03:00"},
    )
    await client.post(
        "/api/v1/ingest/events",
        headers=device_headers,
        json={"event_id": "enzo-1140-real-exit", "card_uid": "0007771111", "occurred_at": "2026-09-10T11:40:00-03:00"},
    )

    # Porteiro clica em "Ignorar leitura por engano" no evento das 09:30
    ev_report = (
        await client.get(
            f"/api/v1/reports/events?start_date=2026-09-10&end_date=2026-09-10&student_id={st1['id']}",
            headers=admin_headers,
        )
    ).json()["items"]
    ev_0930_id = next(e["id"] for e in ev_report if e["external_event_id"] == "enzo-0930-mistake")

    ignore_resp = await client.patch(
        f"/api/v1/events/{ev_0930_id}/operator-action",
        headers=admin_headers,
        json={"is_ignored": True, "observation": "Encostou crachá no recreio por engano"},
    )
    assert ignore_resp.status_code == 200
    assert ignore_resp.json()["event_type"] == "IGNORED_BY_OPERATOR"

    # Agora 11:40 deve ter sido recalculado automaticamente para EXIT!
    ev_after = (
        await client.get(
            f"/api/v1/reports/events?start_date=2026-09-10&end_date=2026-09-10&student_id={st1['id']}",
            headers=admin_headers,
        )
    ).json()["items"]
    by_ext = {e["external_event_id"]: e for e in ev_after}
    assert by_ext["enzo-1140-real-exit"]["event_type"] == "EXIT"

    # 3. Valentina esqueceu o cartão -> Portaria busca pelo nome e registra entrada nominal
    lookup = (
        await client.get("/api/v1/portaria/quick-lookup?q=Valentina", headers=admin_headers)
    ).json()
    assert len(lookup) == 1
    assert lookup[0]["student_id"] == st2_no_card["id"]
    assert lookup[0]["suggested_action"] == "ENTRY"

    manual_resp = await client.post(
        "/api/v1/events/manual",
        headers=admin_headers,
        json={
            "student_id": st2_no_card["id"],
            "occurred_at": "2026-09-10T07:12:00-03:00",
            "reason": "Esqueceu o cartão na mochila de educação física",
        },
    )
    assert manual_resp.status_code == 200
    assert manual_resp.json()["results"][0]["event_type"] == "ENTRY"

    # Verificar métricas profissionais e observações no Dashboard
    dash_final = (
        await client.get("/api/v1/dashboard/today?target_date=2026-09-10", headers=admin_headers)
    ).json()
    assert dash_final["attendance_rate_today"] == 100.0  # 2 de 2 alunos compareceram
    assert dash_final["manual_forgot_card_today"] == 1
    assert dash_final["ignored_by_operator_today"] == 1
    assert len(dash_final["hourly_flow"]) >= 13
    assert len(dash_final["class_attendance"]) == 2
    assert any("mochila" in obs["detail"] for obs in dash_final["observations"])

    # 4. Baixar Dashboard Executivo de Fim de Dia em PDF Vetorial
    pdf_resp = await client.get(
        "/api/v1/reports/eod-dashboard?format=pdf&target_date=2026-09-10",
        headers=admin_headers,
    )
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert pdf_resp.content.startswith(b"%PDF-")

    # 5. Baixar Dashboard Excel com Gráficos Nativos + Star-Schema Power BI
    import io
    from openpyxl import load_workbook

    xlsx_resp = await client.get(
        "/api/v1/reports/eod-dashboard?format=xlsx&target_date=2026-09-10",
        headers=admin_headers,
    )
    assert xlsx_resp.status_code == 200
    wb = load_workbook(io.BytesIO(xlsx_resp.content))
    assert wb.sheetnames == [
        "Dashboard Executivo",
        "Fato_Movimentacoes",
        "Dim_Alunos",
        "Resumo_Turmas",
    ]
    assert len(wb["Dashboard Executivo"]._charts) == 2

    # 6. Validar Conector Oficial Microsoft Power BI (.pbids) e Feed Star-Schema ao vivo
    bi_info = (
        await client.get("/api/v1/bi/connection-info?days=30", headers=admin_headers)
    ).json()
    bi_key = bi_info["bi_readonly_key"]

    pbids_resp = await client.get(
        "/api/v1/bi/powerbi.pbids?public_origin=https://portaria.cooperativaeducacionalsarom.com",
        headers=admin_headers,
    )
    assert pbids_resp.status_code == 200
    assert b"portaria.cooperativaeducacionalsarom.com/api/v1/bi/feed.xlsx" in pbids_resp.content

    bad_feed = await client.get("/api/v1/bi/feed.xlsx?bi_key=wrong")
    assert bad_feed.status_code == 401

    live_feed = await client.get(f"/api/v1/bi/feed.xlsx?bi_key={bi_key}&days=30")
    assert live_feed.status_code == 200
    assert live_feed.content[:2] == b"PK"

    # 7. Validar Dashboards e Exportações Semanal, Mensal e Anual
    for gran, expected_points in (("weekly", 6), ("monthly", 26), ("annual", 12)):
        p_res = await client.get(
            f"/api/v1/analytics/period?granularity={gran}&reference_date=2026-09-10",
            headers=admin_headers,
        )
        assert p_res.status_code == 200
        p_json = p_res.json()
        assert p_json["granularity"] == gran
        assert p_json["avg_attendance_rate"] == 100.0
        assert len(p_json["series"]) >= expected_points

        p_pdf = await client.get(
            f"/api/v1/reports/period-dashboard?granularity={gran}&format=pdf&reference_date=2026-09-10",
            headers=admin_headers,
        )
        assert p_pdf.status_code == 200 and p_pdf.content.startswith(b"%PDF-")

        p_xlsx = await client.get(
            f"/api/v1/reports/period-dashboard?granularity={gran}&format=xlsx&reference_date=2026-09-10",
            headers=admin_headers,
        )
        assert p_xlsx.status_code == 200 and p_xlsx.content[:2] == b"PK"

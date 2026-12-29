import csv
from datetime import UTC, date, datetime
import io
from typing import Sequence

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from app.core.config import get_settings
from app.core.school_classes import (
    SCHOOL_STAGE_CATALOG,
    STANDARD_CLASSES_ORDERED,
    pedagogical_sort_key,
)
from app.models import (
    AccessEvent,
    AccessEventType,
    PresencaAula,
    PresencaAulaOrigem,
    PresencaAulaStatus,
    Sala,
    SigaSyncStatus,
    Student,
)

EVENT_TYPE_PT = {
    AccessEventType.ENTRY: "Entrada",
    AccessEventType.EXIT: "Saída",
    AccessEventType.DUPLICATE: "Repetição / Ruído",
    AccessEventType.BLOCKED_EARLY_EXIT: "Saída Precoce Bloqueada (Engano)",
    AccessEventType.IGNORED_BY_OPERATOR: "Ignorado pela Portaria",
    AccessEventType.UNKNOWN_CARD: "Cartão Desconhecido",
    AccessEventType.IGNORED_INACTIVE: "Aluno Inativo",
}


def _to_local_dt(dt: datetime) -> datetime:
    settings = get_settings()
    aware = dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    return aware.astimezone(settings.school_tz)


def export_events_to_csv(events: Sequence[AccessEvent]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";")
    writer.writerow(
        [
            "ID",
            "Data Escolar",
            "Horário Leitura",
            "Estado / Movimentação",
            "Aluno",
            "Matrícula",
            "Turma",
            "Cartão UID",
            "Leitor",
            "Sem Cartão (Nominal)",
            "Observação",
            "Operador Portaria",
            "Sincronizado Offline",
            "Recalculado Cronologicamente",
        ]
    )

    for ev in events:
        local_occ = _to_local_dt(ev.occurred_at)
        writer.writerow(
            [
                ev.id,
                ev.school_date.strftime("%d/%m/%Y"),
                local_occ.strftime("%d/%m/%Y %H:%M:%S"),
                EVENT_TYPE_PT.get(ev.event_type, ev.event_type.value),
                ev.student.full_name if ev.student else "Não vinculado",
                ev.student.enrollment_code if ev.student else "-",
                ev.student.grade_class if ev.student else "-",
                ev.card_uid,
                ev.device.name if ev.device else "-",
                "Sim" if ev.is_manual_entry else "Não",
                ev.observation or "",
                ev.operator_name or "-",
                "Sim" if ev.is_offline_sync else "Não",
                "Sim" if ev.recalculated else "Não",
            ]
        )

    return ("\ufeff" + buffer.getvalue()).encode("utf-8")


def export_events_and_attendance_to_xlsx(
    events: Sequence[AccessEvent],
    active_students: Sequence[Student],
    start_date: date,
    end_date: date,
) -> bytes:
    """
    Gera a Planilha Corporativa de Auditoria & Frequência em Excel (.xlsx)
    com formatação tabular limpa (painéis congelados, autofiltro nativo,
    linhas zebradas suaves e larguras calibradas — sem gráficos sobrepostos).
    """
    wb = Workbook()

    # Estilos corporativos limpos
    ces_green_fill = PatternFill(start_color="1B6B3A", end_color="1B6B3A", fill_type="solid")
    sub_banner_fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")
    zebra_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    white_fill = PatternFill(start_color="FFFFFF", end_color="FFFFFF", fill_type="solid")

    badge_fills = {
        AccessEventType.ENTRY: PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid"),
        AccessEventType.EXIT: PatternFill(start_color="E0F2FE", end_color="E0F2FE", fill_type="solid"),
        AccessEventType.BLOCKED_EARLY_EXIT: PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid"),
        AccessEventType.UNKNOWN_CARD: PatternFill(start_color="FFEDD5", end_color="FFEDD5", fill_type="solid"),
        AccessEventType.IGNORED_BY_OPERATOR: PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid"),
        AccessEventType.DUPLICATE: PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid"),
        AccessEventType.IGNORED_INACTIVE: PatternFill(start_color="FFE4E6", end_color="FFE4E6", fill_type="solid"),
    }

    title_font = Font(name="Calibri", size=13, bold=True, color="0F172A")
    sub_font = Font(name="Calibri", size=9.5, italic=True, color="475569")
    header_font = Font(name="Calibri", size=10.5, bold=True, color="FFFFFF")
    body_font = Font(name="Calibri", size=10, color="1E293B")
    bold_body_font = Font(name="Calibri", size=10, bold=True, color="0F172A")
    muted_font = Font(name="Calibri", size=9.5, italic=True, color="64748B")

    row_border = Border(
        bottom=Side(style="thin", color="E2E8F0"),
        left=Side(style="thin", color="F1F5F9"),
        right=Side(style="thin", color="F1F5F9"),
    )

    now_br = datetime.now(UTC).astimezone(get_settings().school_tz).strftime("%d/%m/%Y às %H:%M")
    period_str = (
        start_date.strftime("%d/%m/%Y")
        if start_date == end_date
        else f"{start_date.strftime('%d/%m/%Y')} a {end_date.strftime('%d/%m/%Y')}"
    )

    # ==========================================================================
    # ABA 1: AUDITORIA DE MOVIMENTAÇÕES
    # ==========================================================================
    ws_mov = wb.active
    ws_mov.title = "Auditoria de Movimentações"
    ws_mov.views.sheetView[0].showGridLines = True

    headers_mov = [
        "ID",
        "Data",
        "Horário",
        "Estado / Movimentação",
        "Aluno",
        "Matrícula",
        "Turma",
        "Cartão UID",
        "Sem Cartão",
        "Observação / Justificativa",
        "Operador",
        "Leitor",
        "Sync Offline",
        "Recalculado",
    ]
    last_col_mov = get_column_letter(len(headers_mov))

    ws_mov["A1"] = f"Cooperativa Educacional Sarom (CES) — Planilha de Auditoria da Portaria ({period_str})"
    ws_mov["A1"].font = title_font
    ws_mov["A1"].alignment = Alignment(vertical="center")
    ws_mov.merge_cells(f"A1:{last_col_mov}1")
    ws_mov.row_dimensions[1].height = 24

    ws_mov["A2"] = f"Emitido em {now_br} • Total de registros listados: {len(events)}"
    ws_mov["A2"].font = sub_font
    ws_mov["A2"].fill = sub_banner_fill
    ws_mov["A2"].alignment = Alignment(vertical="center")
    ws_mov.merge_cells(f"A2:{last_col_mov}2")
    ws_mov.row_dimensions[2].height = 19

    ws_mov.row_dimensions[3].height = 8

    # Linha 4: Cabeçalho da Tabela com AutoFiltro e Freeze Panes
    ws_mov.row_dimensions[4].height = 26
    for col_idx, h_text in enumerate(headers_mov, start=1):
        cell = ws_mov.cell(row=4, column=col_idx, value=h_text)
        cell.fill = ces_green_fill
        cell.font = header_font
        cell.alignment = Alignment(
            horizontal="left" if col_idx in (5, 10, 11, 12) else "center",
            vertical="center",
        )

    ws_mov.freeze_panes = "A5"

    for idx, ev in enumerate(events):
        row_num = 5 + idx
        ws_mov.row_dimensions[row_num].height = 21
        local_occ = _to_local_dt(ev.occurred_at)
        base_fill = zebra_fill if idx % 2 == 1 else white_fill

        row_values = [
            ev.id,
            ev.school_date.strftime("%d/%m/%Y"),
            local_occ.strftime("%H:%M:%S"),
            EVENT_TYPE_PT.get(ev.event_type, ev.event_type.value),
            ev.student.full_name if ev.student else "Não vinculado",
            ev.student.enrollment_code if ev.student else "—",
            ev.student.grade_class if ev.student else "—",
            ev.card_uid,
            "Sim" if ev.is_manual_entry else "Não",
            ev.observation or "",
            ev.operator_name or "—",
            ev.device.name if ev.device else "—",
            "Sim" if ev.is_offline_sync else "Não",
            "Sim" if ev.recalculated else "Não",
        ]

        for col_idx, val in enumerate(row_values, start=1):
            c = ws_mov.cell(row=row_num, column=col_idx, value=val)
            c.border = row_border
            c.fill = base_fill
            c.font = (
                muted_font
                if ev.is_ignored
                else (bold_body_font if col_idx in (4, 5) else body_font)
            )
            c.alignment = Alignment(
                horizontal="left" if col_idx in (5, 10, 11, 12) else "center",
                vertical="center",
                wrap_text=(col_idx == 10),
            )
            if col_idx == 4 and ev.event_type in badge_fills:
                c.fill = badge_fills[ev.event_type]

    end_row_mov = max(4, 4 + len(events))
    ws_mov.auto_filter.ref = f"A4:{last_col_mov}{end_row_mov}"

    # ==========================================================================
    # ABA 2: FREQUÊNCIA CONSOLIDADA POR ALUNO (ORDEM ED. INFANTIL -> 3º EM)
    # ==========================================================================
    ws_att = wb.create_sheet(title="Frequência por Aluno")
    headers_att = [
        "Turma",
        "Matrícula",
        "Aluno",
        "Cartão Vinculado",
        "Dias Presentes",
        "Entradas",
        "Saídas",
        "Acessos Sem Cartão",
        "Primeira Entrada",
        "Última Movimentação",
    ]
    last_col_att = get_column_letter(len(headers_att))

    ws_att["A1"] = f"Consolidado de Frequência por Aluno — Período: {period_str}"
    ws_att["A1"].font = title_font
    ws_att.merge_cells(f"A1:{last_col_att}1")
    ws_att.row_dimensions[1].height = 24

    ws_att["A2"] = f"Ordenado por segmento escolar (Educação Infantil ao 3º Ano EM) • Emitido em {now_br}"
    ws_att["A2"].font = sub_font
    ws_att["A2"].fill = sub_banner_fill
    ws_att.merge_cells(f"A2:{last_col_att}2")
    ws_att.row_dimensions[2].height = 19
    ws_att.row_dimensions[3].height = 8

    ws_att.row_dimensions[4].height = 26
    for col_idx, h_text in enumerate(headers_att, start=1):
        cell = ws_att.cell(row=4, column=col_idx, value=h_text)
        cell.fill = ces_green_fill
        cell.font = header_font
        cell.alignment = Alignment(
            horizontal="left" if col_idx == 3 else "center",
            vertical="center",
        )
    ws_att.freeze_panes = "A5"

    stats_by_student: dict[int, dict] = {
        st.id: {
            "student": st,
            "days": set(),
            "entries": 0,
            "exits": 0,
            "forgot_card": 0,
            "first_entry": None,
            "last_event": None,
        }
        for st in active_students
    }

    for ev in events:
        if ev.student_id is None:
            continue
        if ev.student_id not in stats_by_student and ev.student is not None:
            stats_by_student[ev.student_id] = {
                "student": ev.student,
                "days": set(),
                "entries": 0,
                "exits": 0,
                "forgot_card": 0,
                "first_entry": None,
                "last_event": None,
            }
        bucket = stats_by_student.get(ev.student_id)
        if not bucket:
            continue

        if ev.is_manual_entry and not ev.is_ignored:
            bucket["forgot_card"] += 1

        local_occ = _to_local_dt(ev.occurred_at)
        if ev.event_type == AccessEventType.ENTRY:
            bucket["entries"] += 1
            bucket["days"].add(ev.school_date)
            if bucket["first_entry"] is None or local_occ < bucket["first_entry"]:
                bucket["first_entry"] = local_occ
        elif ev.event_type == AccessEventType.EXIT:
            bucket["exits"] += 1
            bucket["days"].add(ev.school_date)

        if ev.event_type in (AccessEventType.ENTRY, AccessEventType.EXIT):
            if bucket["last_event"] is None or local_occ > bucket["last_event"]:
                bucket["last_event"] = local_occ

    sorted_buckets = sorted(
        stats_by_student.values(),
        key=lambda b: (
            pedagogical_sort_key(b["student"].grade_class),
            b["student"].full_name.lower(),
        ),
    )

    for idx, bucket in enumerate(sorted_buckets):
        row_num = 5 + idx
        ws_att.row_dimensions[row_num].height = 21
        st: Student = bucket["student"]
        base_fill = zebra_fill if idx % 2 == 1 else white_fill
        vals = [
            st.grade_class,
            st.enrollment_code,
            st.full_name,
            st.card_uid or "Sem cartão",
            len(bucket["days"]),
            bucket["entries"],
            bucket["exits"],
            bucket["forgot_card"],
            bucket["first_entry"].strftime("%d/%m/%Y %H:%M") if bucket["first_entry"] else "—",
            bucket["last_event"].strftime("%d/%m/%Y %H:%M") if bucket["last_event"] else "Sem presença",
        ]
        for col_idx, val in enumerate(vals, start=1):
            c = ws_att.cell(row=row_num, column=col_idx, value=val)
            c.border = row_border
            c.fill = base_fill
            c.font = bold_body_font if col_idx in (1, 3) else body_font
            c.alignment = Alignment(
                horizontal="left" if col_idx == 3 else "center",
                vertical="center",
            )

    end_row_att = max(4, 4 + len(sorted_buckets))
    ws_att.auto_filter.ref = f"A4:{last_col_att}{end_row_att}"

    # Calibrar larguras de colunas com precisão (ignorando as linhas 1 e 2 mescladas!)
    mov_min_widths = {1: 8, 2: 13, 3: 11, 4: 30, 5: 28, 6: 16, 7: 15, 8: 15, 9: 13, 10: 36, 11: 20, 12: 22, 13: 13, 14: 13}
    for col_idx in range(1, len(headers_mov) + 1):
        letter = get_column_letter(col_idx)
        max_len = max(
            (len(str(ws_mov.cell(row=r, column=col_idx).value or "")) for r in range(4, end_row_mov + 1)),
            default=10,
        )
        ws_mov.column_dimensions[letter].width = min(
            max(max_len + 4, mov_min_widths.get(col_idx, 13)), 48
        )

    att_min_widths = {1: 16, 2: 16, 3: 30, 4: 16, 5: 15, 6: 12, 7: 12, 8: 18, 9: 19, 10: 19}
    for col_idx in range(1, len(headers_att) + 1):
        letter = get_column_letter(col_idx)
        max_len = max(
            (len(str(ws_att.cell(row=r, column=col_idx).value or "")) for r in range(4, end_row_att + 1)),
            default=10,
        )
        ws_att.column_dimensions[letter].width = min(
            max(max_len + 4, att_min_widths.get(col_idx, 14)), 44
        )

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def export_siga_contingency_to_xlsx(
    siga_logs: Sequence[object],
    target_date: date | None = None,
    turma_filter: str | None = None,
) -> bytes:
    """
    Gera planilha de contingência (.xlsx) com todas as presenças de sala que ainda
    não foram confirmadas no SIGA Activesoft (PENDING, RETRYING, FAILED, DRY_RUN),
    organizada por Turma, Disciplina e Aluno para lançamento manual ou conferência.
    """
    wb = Workbook()
    ws = wb.active
    ws.title = "Contingência SIGA"
    ws.views.sheetView[0].showGridLines = True

    ces_green_fill = PatternFill(start_color="1B6B3A", end_color="1B6B3A", fill_type="solid")
    sub_banner_fill = PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid")
    zebra_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    white_fill = PatternFill(start_color="FFFFFF", end_color="FFFFFF", fill_type="solid")
    fail_fill = PatternFill(start_color="FFE4E6", end_color="FFE4E6", fill_type="solid")

    title_font = Font(name="Calibri", size=13, bold=True, color="0F172A")
    sub_font = Font(name="Calibri", size=9.5, italic=True, color="92400E")
    header_font = Font(name="Calibri", size=10.5, bold=True, color="FFFFFF")
    body_font = Font(name="Calibri", size=10, color="1E293B")
    bold_font = Font(name="Calibri", size=10, bold=True, color="0F172A")

    row_border = Border(
        bottom=Side(style="thin", color="E2E8F0"),
        left=Side(style="thin", color="F1F5F9"),
        right=Side(style="thin", color="F1F5F9"),
    )

    headers = [
        "Data",
        "Turma",
        "Disciplina",
        "Horário Aula",
        "Diário SIGA",
        "Matrícula",
        "Aluno",
        "Situação",
        "Status Fila SIGA",
        "Tentativas",
        "Último Erro / Motivo",
    ]
    last_col = get_column_letter(len(headers))
    now_br = datetime.now(UTC).astimezone(get_settings().school_tz).strftime("%d/%m/%Y às %H:%M")
    date_label = target_date.strftime("%d/%m/%Y") if target_date else "Todas as datas pendentes"
    turma_label = f"Turma: {turma_filter}" if turma_filter else "Todas as turmas"

    ws["A1"] = f"Cooperativa Educacional Sarom (CES) — Contingência SIGA Activesoft ({date_label})"
    ws["A1"].font = title_font
    ws.merge_cells(f"A1:{last_col}1")
    ws.row_dimensions[1].height = 24

    ws["A2"] = (
        f"{turma_label} • Presenças salvas localmente aguardando confirmação no SIGA • "
        f"Emitido em {now_br} • Total: {len(siga_logs)} registro(s)"
    )
    ws["A2"].font = sub_font
    ws["A2"].fill = sub_banner_fill
    ws.merge_cells(f"A2:{last_col}2")
    ws.row_dimensions[2].height = 19
    ws.row_dimensions[3].height = 8

    ws.row_dimensions[4].height = 26
    for col_idx, h_text in enumerate(headers, start=1):
        cell = ws.cell(row=4, column=col_idx, value=h_text)
        cell.fill = ces_green_fill
        cell.font = header_font
        cell.alignment = Alignment(
            horizontal="left" if col_idx in (3, 7, 11) else "center",
            vertical="center",
        )
    ws.freeze_panes = "A5"

    for idx, log in enumerate(siga_logs):
        row_num = 5 + idx
        ws.row_dimensions[row_num].height = 21
        base_fill = zebra_fill if idx % 2 == 1 else white_fill
        pres = getattr(log, "presenca_aula", None)
        st = getattr(log, "student", None)
        gr = getattr(log, "grade_horaria", None)

        horario = (
            f"{gr.hora_inicio.strftime('%H:%M')}–{gr.hora_fim.strftime('%H:%M')}"
            if gr
            else "—"
        )
        pres_status = (
            PRESENCA_STATUS_PT.get(pres.status, pres.status.value) if pres else "Presente"
        )
        siga_status = SIGA_STATUS_PT.get(log.status, log.status.value)

        vals = [
            pres.school_date.strftime("%d/%m/%Y") if pres else "—",
            gr.turma if gr else "—",
            gr.disciplina if gr else "—",
            horario,
            (gr.siga_diario_id if gr and gr.siga_diario_id else "—"),
            st.enrollment_code if st else "—",
            st.full_name if st else "—",
            pres_status,
            siga_status,
            log.attempts,
            log.error_message or log.response_summary or "Aguardando sincronização",
        ]
        for col_idx, val in enumerate(vals, start=1):
            c = ws.cell(row=row_num, column=col_idx, value=val)
            c.border = row_border
            c.fill = fail_fill if (col_idx == 9 and log.status == SigaSyncStatus.FAILED) else base_fill
            c.font = bold_font if col_idx in (2, 7, 9) else body_font
            c.alignment = Alignment(
                horizontal="left" if col_idx in (3, 7, 11) else "center",
                vertical="center",
                wrap_text=(col_idx == 11),
            )

    end_row = max(4, 4 + len(siga_logs))
    ws.auto_filter.ref = f"A4:{last_col}{end_row}"

    min_widths = {1: 12, 2: 15, 3: 22, 4: 14, 5: 18, 6: 15, 7: 28, 8: 16, 9: 20, 10: 11, 11: 36}
    for col_idx in range(1, len(headers) + 1):
        letter = get_column_letter(col_idx)
        max_len = max(
            (len(str(ws.cell(row=r, column=col_idx).value or "")) for r in range(4, end_row + 1)),
            default=10,
        )
        ws.column_dimensions[letter].width = min(
            max(max_len + 4, min_widths.get(col_idx, 14)), 46
        )

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


PRESENCA_STATUS_PT = {
    PresencaAulaStatus.PRESENT: "Presente",
    PresencaAulaStatus.LATE: "Atraso Tolerado",
    PresencaAulaStatus.UNSCHEDULED_SLOT: "Fora da Grade",
    PresencaAulaStatus.CLASS_MISMATCH: "Turma Divergente",
    PresencaAulaStatus.UNKNOWN_CARD: "Cartão Não Vinculado",
    PresencaAulaStatus.IGNORED_INACTIVE: "Aluno Inativo",
}

PRESENCA_ORIGEM_PT = {
    PresencaAulaOrigem.USB_HID_SALA: "Leitor USB da Sala",
    PresencaAulaOrigem.OFFLINE_SYNC: "Recuperação Offline",
    PresencaAulaOrigem.MANUAL_COORDENACAO: "Lançamento Manual",
}

SIGA_STATUS_PT = {
    SigaSyncStatus.SUCCESS: "Sincronizado (SIGA OK)",
    SigaSyncStatus.DRY_RUN: "Simulado (Dry-Run)",
    SigaSyncStatus.PENDING: "Na Fila",
    SigaSyncStatus.RETRYING: "Retentando",
    SigaSyncStatus.FAILED: "Falha no Envio",
    SigaSyncStatus.SKIPPED: "Não Aplicável",
}


def export_classroom_attendance_to_xlsx(
    presencas: Sequence[PresencaAula],
    target_date: date,
    turma_filter: str | None = None,
) -> bytes:
    """
    Gera planilha Excel (.xlsx) formatada da Chamada nas Salas de Aula
    com cabeçalho institucional CES Sarom, painéis congelados, autofiltro,
    cores semânticas de situação e colunas calibradas.
    """
    wb = Workbook()
    ws = wb.active
    ws.title = "Chamada das Salas"
    ws.views.sheetView[0].showGridLines = True

    ces_green_fill = PatternFill(start_color="1B6B3A", end_color="1B6B3A", fill_type="solid")
    sub_banner_fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")
    zebra_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    white_fill = PatternFill(start_color="FFFFFF", end_color="FFFFFF", fill_type="solid")

    status_fills = {
        PresencaAulaStatus.PRESENT: PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid"),
        PresencaAulaStatus.LATE: PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid"),
        PresencaAulaStatus.CLASS_MISMATCH: PatternFill(start_color="FFEDD5", end_color="FFEDD5", fill_type="solid"),
        PresencaAulaStatus.UNKNOWN_CARD: PatternFill(start_color="FFE4E6", end_color="FFE4E6", fill_type="solid"),
        PresencaAulaStatus.UNSCHEDULED_SLOT: PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid"),
        PresencaAulaStatus.IGNORED_INACTIVE: PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid"),
    }

    title_font = Font(name="Calibri", size=13, bold=True, color="0F172A")
    sub_font = Font(name="Calibri", size=9.5, italic=True, color="475569")
    header_font = Font(name="Calibri", size=10.5, bold=True, color="FFFFFF")
    body_font = Font(name="Calibri", size=10, color="1E293B")
    bold_font = Font(name="Calibri", size=10, bold=True, color="0F172A")

    row_border = Border(
        bottom=Side(style="thin", color="E2E8F0"),
        left=Side(style="thin", color="F1F5F9"),
        right=Side(style="thin", color="F1F5F9"),
    )

    headers = [
        "Data",
        "Horário Leitura",
        "Turma",
        "Matrícula",
        "Aluno",
        "Sala Física",
        "Disciplina",
        "Horário da Aula",
        "Situação na Aula",
        "Diário SIGA",
        "Origem do Registro",
        "Observação",
    ]
    last_col = get_column_letter(len(headers))
    now_br = datetime.now(UTC).astimezone(get_settings().school_tz).strftime("%d/%m/%Y às %H:%M")
    date_str = target_date.strftime("%d/%m/%Y")
    scope_str = f"Turma: {turma_filter}" if turma_filter else "Todas as Turmas (14 Salas)"

    ws["A1"] = f"Cooperativa Educacional Sarom (CES) — Chamada nas Salas de Aula ({date_str})"
    ws["A1"].font = title_font
    ws["A1"].alignment = Alignment(vertical="center")
    ws.merge_cells(f"A1:{last_col}1")
    ws.row_dimensions[1].height = 24

    ws["A2"] = f"{scope_str} • Emitido em {now_br} • Total de registros: {len(presencas)}"
    ws["A2"].font = sub_font
    ws["A2"].fill = sub_banner_fill
    ws["A2"].alignment = Alignment(vertical="center")
    ws.merge_cells(f"A2:{last_col}2")
    ws.row_dimensions[2].height = 19
    ws.row_dimensions[3].height = 8

    ws.row_dimensions[4].height = 26
    for col_idx, h_text in enumerate(headers, start=1):
        cell = ws.cell(row=4, column=col_idx, value=h_text)
        cell.fill = ces_green_fill
        cell.font = header_font
        cell.alignment = Alignment(
            horizontal="left" if col_idx in (5, 6, 7, 12) else "center",
            vertical="center",
        )
    ws.freeze_panes = "A5"

    sorted_rows = sorted(
        presencas,
        key=lambda p: (
            pedagogical_sort_key(
                (p.student.grade_class if p.student else None)
                or (p.grade_horaria.turma if p.grade_horaria else "")
            ),
            p.occurred_at,
        ),
    )

    for idx, p in enumerate(sorted_rows):
        row_num = 5 + idx
        ws.row_dimensions[row_num].height = 21
        local_occ = _to_local_dt(p.occurred_at)
        base_fill = zebra_fill if idx % 2 == 1 else white_fill
        gr = p.grade_horaria
        effective_disc = getattr(p, "disciplina_efetiva", None) or (
            gr.disciplina if gr else "Fora da grade"
        )
        horario_aula = (
            f"{gr.hora_inicio.strftime('%H:%M')}–{gr.hora_fim.strftime('%H:%M')}"
            if gr
            else (f"Extra ({local_occ.strftime('%H:%M')})" if getattr(p, "disciplina_efetiva", None) else "—")
        )
        turma_val = (
            (p.student.grade_class if p.student else None)
            or getattr(p, "turma_efetiva", None)
            or (gr.turma if gr else "—")
        )

        vals = [
            p.school_date.strftime("%d/%m/%Y"),
            local_occ.strftime("%H:%M:%S"),
            turma_val,
            p.student.enrollment_code if p.student else "—",
            p.student.full_name if p.student else f"Cartão {p.card_uid}",
            p.sala.nome if p.sala else f"Sala #{p.sala_id}",
            effective_disc,
            horario_aula,
            PRESENCA_STATUS_PT.get(p.status, p.status.value),
            SIGA_STATUS_PT.get(p.siga_sync_status, p.siga_sync_status.value),
            PRESENCA_ORIGEM_PT.get(p.origem, p.origem.value),
            p.observacao or "",
        ]

        for col_idx, val in enumerate(vals, start=1):
            c = ws.cell(row=row_num, column=col_idx, value=val)
            c.border = row_border
            c.fill = base_fill
            c.font = bold_font if col_idx in (3, 5, 9) else body_font
            c.alignment = Alignment(
                horizontal="left" if col_idx in (5, 6, 7, 12) else "center",
                vertical="center",
                wrap_text=(col_idx == 12),
            )
            if col_idx == 9 and p.status in status_fills:
                c.fill = status_fills[p.status]

    end_row = max(4, 4 + len(sorted_rows))
    ws.auto_filter.ref = f"A4:{last_col}{end_row}"

    min_widths = {1: 12, 2: 14, 3: 15, 4: 15, 5: 28, 6: 26, 7: 22, 8: 15, 9: 19, 10: 21, 11: 19, 12: 34}
    for col_idx in range(1, len(headers) + 1):
        letter = get_column_letter(col_idx)
        max_len = max(
            (len(str(ws.cell(row=r, column=col_idx).value or "")) for r in range(4, end_row + 1)),
            default=10,
        )
        ws.column_dimensions[letter].width = min(
            max(max_len + 4, min_widths.get(col_idx, 14)), 46
        )

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def export_siga_contingency_to_xlsx(
    siga_logs: Sequence[object],
    target_date: date | None = None,
    turma_filter: str | None = None,
) -> bytes:
    """
    Gera planilha de contingência (.xlsx) com todas as presenças de sala que ainda
    não foram confirmadas no SIGA Activesoft (PENDING, RETRYING, FAILED, DRY_RUN),
    organizada por Turma, Disciplina e Aluno para lançamento manual ou conferência.
    """
    wb = Workbook()
    ws = wb.active
    ws.title = "Contingência SIGA"
    ws.views.sheetView[0].showGridLines = True

    ces_green_fill = PatternFill(start_color="1B6B3A", end_color="1B6B3A", fill_type="solid")
    sub_banner_fill = PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid")
    zebra_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    white_fill = PatternFill(start_color="FFFFFF", end_color="FFFFFF", fill_type="solid")
    fail_fill = PatternFill(start_color="FFE4E6", end_color="FFE4E6", fill_type="solid")

    title_font = Font(name="Calibri", size=13, bold=True, color="0F172A")
    sub_font = Font(name="Calibri", size=9.5, italic=True, color="92400E")
    header_font = Font(name="Calibri", size=10.5, bold=True, color="FFFFFF")
    body_font = Font(name="Calibri", size=10, color="1E293B")
    bold_font = Font(name="Calibri", size=10, bold=True, color="0F172A")

    row_border = Border(
        bottom=Side(style="thin", color="E2E8F0"),
        left=Side(style="thin", color="F1F5F9"),
        right=Side(style="thin", color="F1F5F9"),
    )

    headers = [
        "Data",
        "Turma",
        "Disciplina",
        "Horário Aula",
        "Diário SIGA",
        "Matrícula",
        "Aluno",
        "Situação",
        "Status Fila SIGA",
        "Tentativas",
        "Último Erro / Motivo",
    ]
    last_col = get_column_letter(len(headers))
    now_br = datetime.now(UTC).astimezone(get_settings().school_tz).strftime("%d/%m/%Y às %H:%M")
    date_label = target_date.strftime("%d/%m/%Y") if target_date else "Todas as datas pendentes"
    turma_label = f"Turma: {turma_filter}" if turma_filter else "Todas as turmas"

    ws["A1"] = f"Cooperativa Educacional Sarom (CES) — Contingência SIGA Activesoft ({date_label})"
    ws["A1"].font = title_font
    ws.merge_cells(f"A1:{last_col}1")
    ws.row_dimensions[1].height = 24

    ws["A2"] = (
        f"{turma_label} • Presenças salvas localmente aguardando confirmação no SIGA • "
        f"Emitido em {now_br} • Total: {len(siga_logs)} registro(s)"
    )
    ws["A2"].font = sub_font
    ws["A2"].fill = sub_banner_fill
    ws.merge_cells(f"A2:{last_col}2")
    ws.row_dimensions[2].height = 19
    ws.row_dimensions[3].height = 8

    ws.row_dimensions[4].height = 26
    for col_idx, h_text in enumerate(headers, start=1):
        cell = ws.cell(row=4, column=col_idx, value=h_text)
        cell.fill = ces_green_fill
        cell.font = header_font
        cell.alignment = Alignment(
            horizontal="left" if col_idx in (3, 7, 11) else "center",
            vertical="center",
        )
    ws.freeze_panes = "A5"

    for idx, log in enumerate(siga_logs):
        row_num = 5 + idx
        ws.row_dimensions[row_num].height = 21
        base_fill = zebra_fill if idx % 2 == 1 else white_fill
        pres = getattr(log, "presenca_aula", None)
        st = getattr(log, "student", None)
        gr = getattr(log, "grade_horaria", None)

        horario = (
            f"{gr.hora_inicio.strftime('%H:%M')}–{gr.hora_fim.strftime('%H:%M')}"
            if gr
            else "—"
        )
        pres_status = (
            PRESENCA_STATUS_PT.get(pres.status, pres.status.value) if pres else "Presente"
        )
        siga_status = SIGA_STATUS_PT.get(log.status, log.status.value)

        vals = [
            pres.school_date.strftime("%d/%m/%Y") if pres else "—",
            gr.turma if gr else "—",
            gr.disciplina if gr else "—",
            horario,
            (gr.siga_diario_id if gr and gr.siga_diario_id else "—"),
            st.enrollment_code if st else "—",
            st.full_name if st else "—",
            pres_status,
            siga_status,
            log.attempts,
            log.error_message or log.response_summary or "Aguardando sincronização",
        ]
        for col_idx, val in enumerate(vals, start=1):
            c = ws.cell(row=row_num, column=col_idx, value=val)
            c.border = row_border
            c.fill = fail_fill if (col_idx == 9 and log.status == SigaSyncStatus.FAILED) else base_fill
            c.font = bold_font if col_idx in (2, 7, 9) else body_font
            c.alignment = Alignment(
                horizontal="left" if col_idx in (3, 7, 11) else "center",
                vertical="center",
                wrap_text=(col_idx == 11),
            )

    end_row = max(4, 4 + len(siga_logs))
    ws.auto_filter.ref = f"A4:{last_col}{end_row}"

    min_widths = {1: 12, 2: 15, 3: 22, 4: 14, 5: 18, 6: 15, 7: 28, 8: 16, 9: 20, 10: 11, 11: 36}
    for col_idx in range(1, len(headers) + 1):
        letter = get_column_letter(col_idx)
        max_len = max(
            (len(str(ws.cell(row=r, column=col_idx).value or "")) for r in range(4, end_row + 1)),
            default=10,
        )
        ws.column_dimensions[letter].width = min(
            max(max_len + 4, min_widths.get(col_idx, 14)), 46
        )

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def export_class_frequency_summary_to_xlsx(
    presencas: Sequence[PresencaAula],
    active_students: Sequence[Student],
    salas: Sequence[Sala],
    missing_alerts_by_class: dict[str, int],
    target_date: date,
) -> bytes:
    """
    Gera planilha Excel (.xlsx) formatada do Consolidado de Frequência por Turma
    (Educação Infantil ao 3º Ano EM), com linha totalizadora da escola e percentuais nativos.
    """
    wb = Workbook()
    ws = wb.active
    ws.title = "Frequência por Turma"
    ws.views.sheetView[0].showGridLines = True

    ces_green_fill = PatternFill(start_color="1B6B3A", end_color="1B6B3A", fill_type="solid")
    sub_banner_fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")
    zebra_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    white_fill = PatternFill(start_color="FFFFFF", end_color="FFFFFF", fill_type="solid")
    total_fill = PatternFill(start_color="ECFDF5", end_color="ECFDF5", fill_type="solid")
    good_fill = PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid")
    warn_fill = PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid")

    title_font = Font(name="Calibri", size=13, bold=True, color="0F172A")
    sub_font = Font(name="Calibri", size=9.5, italic=True, color="475569")
    header_font = Font(name="Calibri", size=10.5, bold=True, color="FFFFFF")
    body_font = Font(name="Calibri", size=10, color="1E293B")
    bold_font = Font(name="Calibri", size=10, bold=True, color="0F172A")

    row_border = Border(
        bottom=Side(style="thin", color="E2E8F0"),
        left=Side(style="thin", color="F1F5F9"),
        right=Side(style="thin", color="F1F5F9"),
    )
    total_border = Border(
        top=Side(style="medium", color="1B6B3A"),
        bottom=Side(style="double", color="1B6B3A"),
    )

    headers = [
        "Segmento",
        "Turma",
        "Sala Padrão",
        "Matriculados",
        "Presentes em Sala",
        "Sem Registro em Sala",
        "Atrasos Tolerados",
        "Na Escola s/ Leitura na Sala",
        "Frequência (%)",
    ]
    last_col = get_column_letter(len(headers))
    now_br = datetime.now(UTC).astimezone(get_settings().school_tz).strftime("%d/%m/%Y às %H:%M")
    date_str = target_date.strftime("%d/%m/%Y")

    ws["A1"] = f"Cooperativa Educacional Sarom (CES) — Frequência Consolidada por Turma ({date_str})"
    ws["A1"].font = title_font
    ws["A1"].alignment = Alignment(vertical="center")
    ws.merge_cells(f"A1:{last_col}1")
    ws.row_dimensions[1].height = 24

    ws["A2"] = f"Resumo das 16 turmas (Educação Infantil ao Ensino Médio) • Emitido em {now_br}"
    ws["A2"].font = sub_font
    ws["A2"].fill = sub_banner_fill
    ws["A2"].alignment = Alignment(vertical="center")
    ws.merge_cells(f"A2:{last_col}2")
    ws.row_dimensions[2].height = 19
    ws.row_dimensions[3].height = 8

    ws.row_dimensions[4].height = 26
    for col_idx, h_text in enumerate(headers, start=1):
        cell = ws.cell(row=4, column=col_idx, value=h_text)
        cell.fill = ces_green_fill
        cell.font = header_font
        cell.alignment = Alignment(
            horizontal="left" if col_idx in (1, 2, 3) else "center",
            vertical="center",
        )
    ws.freeze_panes = "A5"

    stage_by_class: dict[str, str] = {}
    for stg in SCHOOL_STAGE_CATALOG:
        for cls_name in stg["classes"]:  # type: ignore[index]
            stage_by_class[str(cls_name)] = str(stg["stage_label"])

    sala_by_turma = {s.turma_padrao: s.nome for s in salas if s.turma_padrao}

    tot_enrolled = 0
    tot_present = 0
    tot_late = 0
    tot_missing_room = 0

    for idx, turma in enumerate(STANDARD_CLASSES_ORDERED):
        row_num = 5 + idx
        ws.row_dimensions[row_num].height = 21
        base_fill = zebra_fill if idx % 2 == 1 else white_fill

        enrolled = [s for s in active_students if s.grade_class == turma]
        valid_ids: set[int] = set()
        late_cnt = 0
        for p in presencas:
            p_turma = (p.student.grade_class if p.student else None) or (
                p.grade_horaria.turma if p.grade_horaria else None
            )
            if p_turma == turma:
                if p.student_id and p.status in (PresencaAulaStatus.PRESENT, PresencaAulaStatus.LATE):
                    valid_ids.add(p.student_id)
                if p.status == PresencaAulaStatus.LATE:
                    late_cnt += 1

        present_cnt = len(valid_ids)
        absent_cnt = max(0, len(enrolled) - present_cnt)
        missing_in_room = missing_alerts_by_class.get(turma, 0)
        rate_ratio = (present_cnt / len(enrolled)) if enrolled else 0.0

        tot_enrolled += len(enrolled)
        tot_present += present_cnt
        tot_late += late_cnt
        tot_missing_room += missing_in_room

        vals = [
            stage_by_class.get(turma, "Outro"),
            turma,
            sala_by_turma.get(turma, "Multiturma"),
            len(enrolled),
            present_cnt,
            absent_cnt,
            late_cnt,
            missing_in_room,
            rate_ratio,
        ]
        for col_idx, val in enumerate(vals, start=1):
            c = ws.cell(row=row_num, column=col_idx, value=val)
            c.border = row_border
            c.fill = base_fill
            c.font = bold_font if col_idx in (2, 5, 9) else body_font
            c.alignment = Alignment(
                horizontal="left" if col_idx in (1, 2, 3) else "center",
                vertical="center",
            )
            if col_idx == 9:
                c.number_format = "0.0%"
                if enrolled:
                    c.fill = good_fill if rate_ratio >= 0.75 else warn_fill

    # Linha Totalizadora da Escola
    total_row = 5 + len(STANDARD_CLASSES_ORDERED)
    ws.row_dimensions[total_row].height = 24
    school_ratio = (tot_present / tot_enrolled) if tot_enrolled else 0.0
    total_vals = [
        "TOTAL DA ESCOLA",
        f"{len(STANDARD_CLASSES_ORDERED)} turmas",
        "—",
        tot_enrolled,
        tot_present,
        max(0, tot_enrolled - tot_present),
        tot_late,
        tot_missing_room,
        school_ratio,
    ]
    for col_idx, val in enumerate(total_vals, start=1):
        c = ws.cell(row=total_row, column=col_idx, value=val)
        c.fill = total_fill
        c.font = bold_font
        c.border = total_border
        c.alignment = Alignment(
            horizontal="left" if col_idx in (1, 2, 3) else "center",
            vertical="center",
        )
        if col_idx == 9:
            c.number_format = "0.0%"

    ws.auto_filter.ref = f"A4:{last_col}{total_row - 1}"

    min_widths = {1: 24, 2: 16, 3: 28, 4: 15, 5: 18, 6: 21, 7: 18, 8: 26, 9: 16}
    for col_idx in range(1, len(headers) + 1):
        letter = get_column_letter(col_idx)
        max_len = max(
            (len(str(ws.cell(row=r, column=col_idx).value or "")) for r in range(4, total_row + 1)),
            default=10,
        )
        ws.column_dimensions[letter].width = min(
            max(max_len + 4, min_widths.get(col_idx, 14)), 44
        )

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def export_siga_contingency_to_xlsx(
    siga_logs: Sequence[object],
    target_date: date | None = None,
    turma_filter: str | None = None,
) -> bytes:
    """
    Gera planilha de contingência (.xlsx) com todas as presenças de sala que ainda
    não foram confirmadas no SIGA Activesoft (PENDING, RETRYING, FAILED, DRY_RUN),
    organizada por Turma, Disciplina e Aluno para lançamento manual ou conferência.
    """
    wb = Workbook()
    ws = wb.active
    ws.title = "Contingência SIGA"
    ws.views.sheetView[0].showGridLines = True

    ces_green_fill = PatternFill(start_color="1B6B3A", end_color="1B6B3A", fill_type="solid")
    sub_banner_fill = PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid")
    zebra_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    white_fill = PatternFill(start_color="FFFFFF", end_color="FFFFFF", fill_type="solid")
    fail_fill = PatternFill(start_color="FFE4E6", end_color="FFE4E6", fill_type="solid")

    title_font = Font(name="Calibri", size=13, bold=True, color="0F172A")
    sub_font = Font(name="Calibri", size=9.5, italic=True, color="92400E")
    header_font = Font(name="Calibri", size=10.5, bold=True, color="FFFFFF")
    body_font = Font(name="Calibri", size=10, color="1E293B")
    bold_font = Font(name="Calibri", size=10, bold=True, color="0F172A")

    row_border = Border(
        bottom=Side(style="thin", color="E2E8F0"),
        left=Side(style="thin", color="F1F5F9"),
        right=Side(style="thin", color="F1F5F9"),
    )

    headers = [
        "Data",
        "Turma",
        "Disciplina",
        "Horário Aula",
        "Diário SIGA",
        "Matrícula",
        "Aluno",
        "Situação",
        "Status Fila SIGA",
        "Tentativas",
        "Último Erro / Motivo",
    ]
    last_col = get_column_letter(len(headers))
    now_br = datetime.now(UTC).astimezone(get_settings().school_tz).strftime("%d/%m/%Y às %H:%M")
    date_label = target_date.strftime("%d/%m/%Y") if target_date else "Todas as datas pendentes"
    turma_label = f"Turma: {turma_filter}" if turma_filter else "Todas as turmas"

    ws["A1"] = f"Cooperativa Educacional Sarom (CES) — Contingência SIGA Activesoft ({date_label})"
    ws["A1"].font = title_font
    ws.merge_cells(f"A1:{last_col}1")
    ws.row_dimensions[1].height = 24

    ws["A2"] = (
        f"{turma_label} • Presenças salvas localmente aguardando confirmação no SIGA • "
        f"Emitido em {now_br} • Total: {len(siga_logs)} registro(s)"
    )
    ws["A2"].font = sub_font
    ws["A2"].fill = sub_banner_fill
    ws.merge_cells(f"A2:{last_col}2")
    ws.row_dimensions[2].height = 19
    ws.row_dimensions[3].height = 8

    ws.row_dimensions[4].height = 26
    for col_idx, h_text in enumerate(headers, start=1):
        cell = ws.cell(row=4, column=col_idx, value=h_text)
        cell.fill = ces_green_fill
        cell.font = header_font
        cell.alignment = Alignment(
            horizontal="left" if col_idx in (3, 7, 11) else "center",
            vertical="center",
        )
    ws.freeze_panes = "A5"

    for idx, log in enumerate(siga_logs):
        row_num = 5 + idx
        ws.row_dimensions[row_num].height = 21
        base_fill = zebra_fill if idx % 2 == 1 else white_fill
        pres = getattr(log, "presenca_aula", None)
        st = getattr(log, "student", None)
        gr = getattr(log, "grade_horaria", None)

        horario = (
            f"{gr.hora_inicio.strftime('%H:%M')}–{gr.hora_fim.strftime('%H:%M')}"
            if gr
            else "—"
        )
        pres_status = (
            PRESENCA_STATUS_PT.get(pres.status, pres.status.value) if pres else "Presente"
        )
        siga_status = SIGA_STATUS_PT.get(log.status, log.status.value)

        vals = [
            pres.school_date.strftime("%d/%m/%Y") if pres else "—",
            gr.turma if gr else "—",
            gr.disciplina if gr else "—",
            horario,
            (gr.siga_diario_id if gr and gr.siga_diario_id else "—"),
            st.enrollment_code if st else "—",
            st.full_name if st else "—",
            pres_status,
            siga_status,
            log.attempts,
            log.error_message or log.response_summary or "Aguardando sincronização",
        ]
        for col_idx, val in enumerate(vals, start=1):
            c = ws.cell(row=row_num, column=col_idx, value=val)
            c.border = row_border
            c.fill = fail_fill if (col_idx == 9 and log.status == SigaSyncStatus.FAILED) else base_fill
            c.font = bold_font if col_idx in (2, 7, 9) else body_font
            c.alignment = Alignment(
                horizontal="left" if col_idx in (3, 7, 11) else "center",
                vertical="center",
                wrap_text=(col_idx == 11),
            )

    end_row = max(4, 4 + len(siga_logs))
    ws.auto_filter.ref = f"A4:{last_col}{end_row}"

    min_widths = {1: 12, 2: 15, 3: 22, 4: 14, 5: 18, 6: 15, 7: 28, 8: 16, 9: 20, 10: 11, 11: 36}
    for col_idx in range(1, len(headers) + 1):
        letter = get_column_letter(col_idx)
        max_len = max(
            (len(str(ws.cell(row=r, column=col_idx).value or "")) for r in range(4, end_row + 1)),
            default=10,
        )
        ws.column_dimensions[letter].width = min(
            max(max_len + 4, min_widths.get(col_idx, 14)), 46
        )

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()

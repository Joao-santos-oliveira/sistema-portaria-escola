import csv
from datetime import UTC, date, datetime
import io
from typing import Sequence

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from app.core.config import get_settings
from app.core.school_classes import pedagogical_sort_key
from app.models import AccessEvent, AccessEventType, Student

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

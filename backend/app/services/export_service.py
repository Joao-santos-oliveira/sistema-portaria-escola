import csv
from datetime import UTC, date, datetime
import io
from typing import Sequence

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from app.core.config import get_settings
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
            "Tipo Movimentação",
            "Aluno",
            "Matrícula",
            "Turma",
            "Cartão UID",
            "Leitor",
            "Sem Cartão (Manual)",
            "Observação",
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
                ev.observation or "-",
                "Sim" if ev.is_offline_sync else "Não",
                "Sim" if ev.recalculated else "Não",
            ]
        )

    # UTF-8 BOM para abrir com acentuação perfeita no Excel em português
    return ("\ufeff" + buffer.getvalue()).encode("utf-8")


def export_events_and_attendance_to_xlsx(
    events: Sequence[AccessEvent],
    active_students: Sequence[Student],
    start_date: date,
    end_date: date,
) -> bytes:
    wb = Workbook()

    # Paleta CES Cooperativa Educacional Sarom
    ces_green_fill = PatternFill(start_color="1B6B3A", end_color="1B6B3A", fill_type="solid")
    ces_amber_fill = PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid")
    entry_fill = PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid")
    exit_fill = PatternFill(start_color="DBEAFE", end_color="DBEAFE", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    title_font = Font(name="Calibri", size=13, bold=True, color="1B6B3A")
    thin_border = Border(
        left=Side(style="thin", color="E5E7EB"),
        right=Side(style="thin", color="E5E7EB"),
        top=Side(style="thin", color="E5E7EB"),
        bottom=Side(style="thin", color="E5E7EB"),
    )

    # --------------------------------------------------------------------------
    # Aba 1: Movimentações Detalhadas
    # --------------------------------------------------------------------------
    ws_mov = wb.active
    ws_mov.title = "Movimentações"

    ws_mov["A1"] = (
        f"Cooperativa Educacional Sarom (CES) — Relatório de Movimentação "
        f"({start_date.strftime('%d/%m/%Y')} a {end_date.strftime('%d/%m/%Y')})"
    )
    ws_mov["A1"].font = title_font
    ws_mov.merge_cells("A1:K1")

    headers_mov = [
        "ID",
        "Data",
        "Horário",
        "Movimentação",
        "Aluno",
        "Matrícula",
        "Turma",
        "Cartão UID",
        "Dispositivo",
        "Sem Cartão",
        "Observação",
        "Sync Offline",
        "Recalculado",
    ]
    ws_mov.append([])
    ws_mov.append(headers_mov)

    for col_idx in range(1, len(headers_mov) + 1):
        cell = ws_mov.cell(row=3, column=col_idx)
        cell.fill = ces_green_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for row_offset, ev in enumerate(events, start=4):
        local_occ = _to_local_dt(ev.occurred_at)
        row_values = [
            ev.id,
            ev.school_date.strftime("%d/%m/%Y"),
            local_occ.strftime("%H:%M:%S"),
            EVENT_TYPE_PT.get(ev.event_type, ev.event_type.value),
            ev.student.full_name if ev.student else "Não vinculado",
            ev.student.enrollment_code if ev.student else "-",
            ev.student.grade_class if ev.student else "-",
            ev.card_uid,
            ev.device.name if ev.device else "-",
            "Sim" if ev.is_manual_entry else "Não",
            ev.observation or "-",
            "Sim" if ev.is_offline_sync else "Não",
            "Sim" if ev.recalculated else "Não",
        ]
        for col_idx, val in enumerate(row_values, start=1):
            c = ws_mov.cell(row=row_offset, column=col_idx, value=val)
            c.border = thin_border
            if col_idx == 4:
                if ev.event_type == AccessEventType.ENTRY:
                    c.fill = entry_fill
                elif ev.event_type == AccessEventType.EXIT:
                    c.fill = exit_fill
                elif ev.event_type == AccessEventType.UNKNOWN_CARD:
                    c.fill = ces_amber_fill

    # --------------------------------------------------------------------------
    # Aba 2: Resumo de Frequência / Presença por Aluno
    # --------------------------------------------------------------------------
    ws_att = wb.create_sheet(title="Frequência por Aluno")
    ws_att["A1"] = (
        f"Resumo de Frequência e Permanência — {start_date.strftime('%d/%m/%Y')} "
        f"a {end_date.strftime('%d/%m/%Y')}"
    )
    ws_att["A1"].font = title_font
    ws_att.merge_cells("A1:H1")

    headers_att = [
        "Matrícula",
        "Aluno",
        "Turma",
        "Dias com Presença",
        "Total Entradas",
        "Total Saídas",
        "Primeira Entrada (Período)",
        "Última Movimentação",
    ]
    ws_att.append([])
    ws_att.append(headers_att)
    for col_idx in range(1, len(headers_att) + 1):
        cell = ws_att.cell(row=3, column=col_idx)
        cell.fill = ces_green_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    # Agregar métricas por aluno
    stats_by_student: dict[int, dict] = {
        st.id: {
            "student": st,
            "days": set(),
            "entries": 0,
            "exits": 0,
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
                "first_entry": None,
                "last_event": None,
            }
        bucket = stats_by_student.get(ev.student_id)
        if not bucket:
            continue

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
        key=lambda b: (b["student"].grade_class, b["student"].full_name),
    )

    for row_idx, bucket in enumerate(sorted_buckets, start=4):
        st: Student = bucket["student"]
        vals = [
            st.enrollment_code,
            st.full_name,
            st.grade_class,
            len(bucket["days"]),
            bucket["entries"],
            bucket["exits"],
            bucket["first_entry"].strftime("%d/%m/%Y %H:%M") if bucket["first_entry"] else "-",
            bucket["last_event"].strftime("%d/%m/%Y %H:%M") if bucket["last_event"] else "Sem registro",
        ]
        for col_idx, val in enumerate(vals, start=1):
            c = ws_att.cell(row=row_idx, column=col_idx, value=val)
            c.border = thin_border

    for ws in (ws_mov, ws_att):
        for col in ws.columns:
            col_letter = get_column_letter(col[0].column)
            max_len = max((len(str(cell.value or "")) for cell in col[2:]), default=12)
            ws.column_dimensions[col_letter].width = min(max(max_len + 4, 12), 42)

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()

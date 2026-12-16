from datetime import UTC, datetime
import io
import json
from pathlib import Path
from typing import Sequence

from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.shapes import Drawing, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image as RLImage,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.core.config import get_settings
from app.models import AccessEvent, Student
from app.schemas import DashboardSummary
from app.services.export_service import EVENT_TYPE_PT

LOGO_PATH = Path(__file__).resolve().parent.parent / "assets" / "logo-ces.png"


def _to_local_dt(dt: datetime) -> datetime:
    settings = get_settings()
    aware = dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    return aware.astimezone(settings.school_tz)


# ==============================================================================
# 1. DASHBOARD EXECUTIVO DE FIM DE DIA EM PDF VETORIAL (A4 PAISAGEM)
# ==============================================================================
def generate_eod_executive_pdf(summary: DashboardSummary) -> bytes:
    """
    Gera um Dashboard Executivo de Fechamento Diário em PDF A4 Paisagem
    com identidade CES Sarom, KPIs, gráficos vetoriais e resumo por turma.
    """
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
        title=f"Dashboard Fechamento Diário - {summary.school_date}",
    )

    ces_green = colors.HexColor("#1B6B3A")
    ces_amber = colors.HexColor("#F5A623")
    sky_blue = colors.HexColor("#0284C7")
    slate_900 = colors.HexColor("#0F172A")
    slate_600 = colors.HexColor("#475569")
    slate_200 = colors.HexColor("#E2E8F0")
    slate_50 = colors.HexColor("#F8FAFC")

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "CesTitle",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=16,
        leading=20,
        textColor=slate_900,
        spaceAfter=2,
    )
    sub_style = ParagraphStyle(
        "CesSub",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        leading=12,
        textColor=slate_600,
    )
    section_style = ParagraphStyle(
        "CesSection",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=10.5,
        leading=14,
        textColor=ces_green,
        spaceBefore=6,
        spaceAfter=4,
    )

    elements = []

    # Cabeçalho com Logo CES + Data
    date_br = summary.school_date.strftime("%d/%m/%Y")
    now_br = datetime.now(UTC).astimezone(get_settings().school_tz).strftime("%d/%m/%Y às %H:%M")

    header_left = [
        Paragraph("Dashboard Executivo de Fechamento Diário", title_style),
        Paragraph(
            f"Cooperativa Educacional Sarom (CES) • Data Letiva: <b>{date_br}</b> • Emitido em {now_br}",
            sub_style,
        ),
    ]

    if LOGO_PATH.exists():
        logo_img = RLImage(str(LOGO_PATH), width=28 * mm, height=16 * mm, kind="proportional")
        header_tbl = Table([[logo_img, header_left]], colWidths=[34 * mm, 235 * mm])
    else:
        header_tbl = Table([[header_left]], colWidths=[269 * mm])

    header_tbl.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("LINEBELOW", (0, 0), (-1, 0), 1.2, ces_green),
            ]
        )
    )
    elements.append(header_tbl)
    elements.append(Spacer(1, 5 * mm))

    # Faixa de KPIs Executivos (5 cartões limpos)
    def _kpi_box(label: str, value: str, caption: str) -> Drawing:
        d = Drawing(51 * mm, 21 * mm)
        d.add(
            Rect(
                0,
                0,
                51 * mm,
                21 * mm,
                rx=4,
                ry=4,
                fillColor=slate_50,
                strokeColor=slate_200,
                strokeWidth=0.8,
            )
        )
        d.add(
            String(
                4 * mm,
                15.5 * mm,
                label.upper(),
                fontName="Helvetica-Bold",
                fontSize=7,
                fillColor=slate_600,
            )
        )
        d.add(
            String(
                4 * mm,
                7.8 * mm,
                value,
                fontName="Helvetica-Bold",
                fontSize=15,
                fillColor=slate_900,
            )
        )
        d.add(
            String(
                4 * mm,
                2.8 * mm,
                caption,
                fontName="Helvetica",
                fontSize=7,
                fillColor=slate_600,
            )
        )
        return d

    kpi_row = [
        _kpi_box(
            "Taxa de Presença",
            f"{summary.attendance_rate_today:.1f}%",
            f"{summary.unique_students_attended_today} de {summary.total_active_students} alunos",
        ),
        _kpi_box(
            "Média (7 Dias)",
            f"{summary.avg_attendance_rate_7d:.1f}%",
            f"Pico: {summary.peak_entry_hour or '—'}",
        ),
        _kpi_box(
            "Total Entradas",
            str(summary.entries_today),
            f"{summary.manual_forgot_card_today} sem cartão RFID",
        ),
        _kpi_box(
            "Total Saídas",
            str(summary.exits_today),
            f"{summary.currently_inside_count} ainda na escola",
        ),
        _kpi_box(
            "Permanência Média",
            f"{summary.avg_dwell_minutes_today} min",
            f"{summary.blocked_early_exits_today} enganos bloqueados",
        ),
    ]
    kpi_table = Table([kpi_row], colWidths=[53.8 * mm] * 5)
    kpi_table.setStyle(TableStyle([("ALIGN", (0, 0), (-1, -1), "CENTER")]))
    elements.append(kpi_table)
    elements.append(Spacer(1, 5 * mm))

    # Linha Central: Gráfico Vetorial de Fluxo Horário (Esquerda) + Gráfico Presença por Turma (Direita)
    flow_points = summary.hourly_flow or []
    flow_drawing = Drawing(140 * mm, 58 * mm)
    flow_drawing.add(
        String(
            0,
            53 * mm,
            "Fluxo de Entradas vs. Saídas por Horário",
            fontName="Helvetica-Bold",
            fontSize=9.5,
            fillColor=slate_900,
        )
    )
    bc_flow = VerticalBarChart()
    bc_flow.x = 8 * mm
    bc_flow.y = 8 * mm
    bc_flow.width = 128 * mm
    bc_flow.height = 40 * mm
    entries_series = [p.entries for p in flow_points] or [0]
    exits_series = [p.exits for p in flow_points] or [0]
    bc_flow.data = [entries_series, exits_series]
    bc_flow.categoryAxis.categoryNames = [p.hour_label for p in flow_points] or ["07h"]
    bc_flow.categoryAxis.labels.fontName = "Helvetica"
    bc_flow.categoryAxis.labels.fontSize = 7
    bc_flow.valueAxis.valueMin = 0
    max_v = max([1, *entries_series, *exits_series])
    bc_flow.valueAxis.valueMax = max_v + max(1, int(max_v * 0.2))
    bc_flow.valueAxis.labels.fontSize = 7
    bc_flow.bars[0].fillColor = ces_green
    bc_flow.bars[0].strokeColor = None
    bc_flow.bars[1].fillColor = sky_blue
    bc_flow.bars[1].strokeColor = None
    flow_drawing.add(bc_flow)

    # Gráfico de Presença por Turma (%)
    cls_items = summary.class_attendance or []
    cls_drawing = Drawing(122 * mm, 58 * mm)
    cls_drawing.add(
        String(
            0,
            53 * mm,
            "Taxa de Comparecimento por Turma (%)",
            fontName="Helvetica-Bold",
            fontSize=9.5,
            fillColor=slate_900,
        )
    )
    bc_cls = VerticalBarChart()
    bc_cls.x = 9 * mm
    bc_cls.y = 8 * mm
    bc_cls.width = 110 * mm
    bc_cls.height = 40 * mm
    bc_cls.data = [[c.attendance_rate for c in cls_items] or [0]]
    bc_cls.categoryAxis.categoryNames = [c.grade_class for c in cls_items] or ["Geral"]
    bc_cls.categoryAxis.labels.fontName = "Helvetica"
    bc_cls.categoryAxis.labels.fontSize = 7
    bc_cls.valueAxis.valueMin = 0
    bc_cls.valueAxis.valueMax = 100
    bc_cls.valueAxis.valueStep = 25
    bc_cls.valueAxis.labels.fontSize = 7
    bc_cls.bars[0].fillColor = ces_amber
    bc_cls.bars[0].strokeColor = None
    cls_drawing.add(bc_cls)

    charts_tbl = Table([[flow_drawing, cls_drawing]], colWidths=[144 * mm, 125 * mm])
    charts_tbl.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    elements.append(charts_tbl)
    elements.append(Spacer(1, 4 * mm))

    # Rodapé Analítico: Tabela de Frequência por Turma + Observações do Dia
    elements.append(Paragraph("Consolidado por Turma & Ocorrências Registradas", section_style))

    cls_rows = [["Turma", "Matriculados", "Presentes no Dia", "Taxa (%)", "Ainda na Escola"]]
    for c in cls_items[:8]:
        cls_rows.append(
            [
                c.grade_class,
                str(c.total_students),
                str(c.attended_today),
                f"{c.attendance_rate:.1f}%",
                str(c.currently_inside),
            ]
        )
    if len(cls_rows) == 1:
        cls_rows.append(["Sem turmas ativas", "0", "0", "0.0%", "0"])

    t_cls = Table(cls_rows, colWidths=[36 * mm, 24 * mm, 28 * mm, 22 * mm, 26 * mm])
    t_cls.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), ces_green),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 7.8),
                ("ALIGN", (1, 0), (-1, -1), "CENTER"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, slate_50]),
                ("GRID", (0, 0), (-1, -1), 0.4, slate_200),
                ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
            ]
        )
    )

    obs_lines = []
    for obs in (summary.observations or [])[:5]:
        obs_lines.append(
            Paragraph(
                f"• <b>[{obs.category}] {obs.title}:</b> {obs.detail}",
                ParagraphStyle(
                    "ObsItem",
                    parent=sub_style,
                    fontSize=7.8,
                    leading=10.5,
                    spaceAfter=2.5,
                ),
            )
        )
    if not obs_lines:
        obs_lines.append(
            Paragraph("• Nenhuma ocorrência atípica registrada na data.", sub_style)
        )

    bottom_tbl = Table([[t_cls, obs_lines]], colWidths=[142 * mm, 127 * mm])
    bottom_tbl.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    elements.append(bottom_tbl)

    doc.build(elements)
    return buf.getvalue()


# ==============================================================================
# 2. EXCEL EXECUTIVO (.XLSX) COM GRÁFICOS NATIVOS EMBUTIDOS + MODELO POWER BI
# ==============================================================================
def generate_eod_executive_xlsx(
    summary: DashboardSummary,
    events: Sequence[AccessEvent],
    students: Sequence[Student],
) -> bytes:
    """
    Gera arquivo Excel (.xlsx) de Fechamento Diário com:
    - Aba 1 'Dashboard Executivo': KPIs formatados + 2 Gráficos Nativos do Excel!
    - Aba 2 'Fato_Movimentacoes': Tabela Fato limpa para Power BI / Power Query.
    - Aba 3 'Dim_Alunos': Tabela Dimensão de Alunos para modelo estrela Power BI.
    - Aba 4 'Resumo_Turmas': Consolidado de presença por turma.
    """
    wb = Workbook()

    ces_green = PatternFill(start_color="1B6B3A", end_color="1B6B3A", fill_type="solid")
    soft_bg = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    kpi_bg = PatternFill(start_color="ECFDF5", end_color="ECFDF5", fill_type="solid")
    header_font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    title_font = Font(name="Calibri", size=15, bold=True, color="1B6B3A")
    kpi_val_font = Font(name="Calibri", size=16, bold=True, color="0F172A")
    kpi_lbl_font = Font(name="Calibri", size=9, bold=True, color="475569")
    thin_border = Border(
        left=Side(style="thin", color="E2E8F0"),
        right=Side(style="thin", color="E2E8F0"),
        top=Side(style="thin", color="E2E8F0"),
        bottom=Side(style="thin", color="E2E8F0"),
    )

    # --------------------------------------------------------------------------
    # Aba 1: Dashboard Executivo (Visual com Gráficos Nativos do Excel)
    # --------------------------------------------------------------------------
    ws_dash = wb.active
    ws_dash.title = "Dashboard Executivo"
    ws_dash.views.sheetView[0].showGridLines = False

    ws_dash["B2"] = (
        f"DASHBOARD DE FECHAMENTO DIÁRIO — {summary.school_date.strftime('%d/%m/%Y')}"
    )
    ws_dash["B2"].font = title_font
    ws_dash["B3"] = (
        "Cooperativa Educacional Sarom (CES) • Relatório compatível com Excel & Microsoft Power BI"
    )
    ws_dash["B3"].font = Font(name="Calibri", size=10, italic=True, color="64748B")

    kpis = [
        ("B", "PRESENÇA DO DIA", f"{summary.attendance_rate_today:.1f}%"),
        ("D", "MÉDIA (7 DIAS)", f"{summary.avg_attendance_rate_7d:.1f}%"),
        ("F", "TOTAL ENTRADAS", summary.entries_today),
        ("H", "TOTAL SAÍDAS", summary.exits_today),
        ("J", "SEM CARTÃO RFID", summary.manual_forgot_card_today),
    ]
    for col_letter, lbl, val in kpis:
        c_lbl = ws_dash[f"{col_letter}5"]
        c_val = ws_dash[f"{col_letter}6"]
        c_lbl.value = lbl
        c_lbl.font = kpi_lbl_font
        c_lbl.fill = kpi_bg
        c_lbl.border = thin_border
        c_val.value = val
        c_val.font = kpi_val_font
        c_val.fill = kpi_bg
        c_val.border = thin_border
        c_val.alignment = Alignment(horizontal="left", vertical="center")
        ws_dash.column_dimensions[col_letter].width = 20

    # Tabela auxiliar para o Gráfico 1 (Fluxo Horário) nas linhas 26+
    ws_dash["B26"] = "Horário"
    ws_dash["C26"] = "Entradas"
    ws_dash["D26"] = "Saídas"
    for col_i in ("B", "C", "D"):
        ws_dash[f"{col_i}26"].fill = ces_green
        ws_dash[f"{col_i}26"].font = header_font

    flow_rows = summary.hourly_flow or []
    for idx, pt in enumerate(flow_rows, start=27):
        ws_dash[f"B{idx}"] = pt.hour_label
        ws_dash[f"C{idx}"] = pt.entries
        ws_dash[f"D{idx}"] = pt.exits

    if flow_rows:
        chart_flow = BarChart()
        chart_flow.type = "col"
        chart_flow.style = 10
        chart_flow.title = "Fluxo de Movimentação por Horário"
        chart_flow.y_axis.title = "Passagens"
        chart_flow.x_axis.title = "Hora"
        data_ref = Reference(
            ws_dash, min_col=3, min_row=26, max_col=4, max_row=26 + len(flow_rows)
        )
        cats_ref = Reference(
            ws_dash, min_col=2, min_row=27, max_row=26 + len(flow_rows)
        )
        chart_flow.add_data(data_ref, titles_from_data=True)
        chart_flow.set_categories(cats_ref)
        chart_flow.width = 16
        chart_flow.height = 9
        ws_dash.add_chart(chart_flow, "B8")

    # Tabela auxiliar + Gráfico 2 (Frequência por Turma)
    ws_dash["G26"] = "Turma"
    ws_dash["H26"] = "Compareceram"
    ws_dash["I26"] = "Matriculados"
    ws_dash["J26"] = "Taxa (%)"
    for col_i in ("G", "H", "I", "J"):
        ws_dash[f"{col_i}26"].fill = ces_green
        ws_dash[f"{col_i}26"].font = header_font

    cls_rows = summary.class_attendance or []
    for idx, c in enumerate(cls_rows, start=27):
        ws_dash[f"G{idx}"] = c.grade_class
        ws_dash[f"H{idx}"] = c.attended_today
        ws_dash[f"I{idx}"] = c.total_students
        ws_dash[f"J{idx}"] = c.attendance_rate

    if cls_rows:
        chart_cls = BarChart()
        chart_cls.type = "col"
        chart_cls.style = 11
        chart_cls.title = "Presença por Turma (Alunos)"
        data_ref2 = Reference(
            ws_dash, min_col=8, min_row=26, max_col=9, max_row=26 + len(cls_rows)
        )
        cats_ref2 = Reference(
            ws_dash, min_col=7, min_row=27, max_row=26 + len(cls_rows)
        )
        chart_cls.add_data(data_ref2, titles_from_data=True)
        chart_cls.set_categories(cats_ref2)
        chart_cls.width = 14
        chart_cls.height = 9
        ws_dash.add_chart(chart_cls, "G8")

    # --------------------------------------------------------------------------
    # Aba 2: Fato_Movimentacoes (Star-Schema Power BI)
    # --------------------------------------------------------------------------
    ws_fact = wb.create_sheet(title="Fato_Movimentacoes")
    fact_headers = [
        "event_id",
        "school_date",
        "occurred_at_local",
        "hour_of_day",
        "event_type_code",
        "event_type_label",
        "student_id",
        "enrollment_code",
        "student_name",
        "grade_class",
        "card_uid",
        "device_code",
        "is_manual_forgot_card",
        "is_offline_sync",
        "is_recalculated",
        "observation",
    ]
    ws_fact.append(fact_headers)
    for col_idx in range(1, len(fact_headers) + 1):
        c = ws_fact.cell(row=1, column=col_idx)
        c.fill = ces_green
        c.font = header_font

    for ev in events:
        loc = _to_local_dt(ev.occurred_at)
        ws_fact.append(
            [
                ev.id,
                ev.school_date.isoformat(),
                loc.strftime("%Y-%m-%d %H:%M:%S"),
                loc.hour,
                ev.event_type.value,
                EVENT_TYPE_PT.get(ev.event_type, ev.event_type.value),
                ev.student_id,
                ev.student.enrollment_code if ev.student else None,
                ev.student.full_name if ev.student else "Não vinculado",
                ev.student.grade_class if ev.student else None,
                ev.card_uid,
                ev.device.device_code if ev.device else None,
                1 if ev.is_manual_entry else 0,
                1 if ev.is_offline_sync else 0,
                1 if ev.recalculated else 0,
                ev.observation or "",
            ]
        )

    # --------------------------------------------------------------------------
    # Aba 3: Dim_Alunos (Star-Schema Power BI)
    # --------------------------------------------------------------------------
    ws_dim = wb.create_sheet(title="Dim_Alunos")
    dim_headers = [
        "student_id",
        "enrollment_code",
        "full_name",
        "grade_class",
        "has_rfid_card",
        "card_uid",
        "is_active",
    ]
    ws_dim.append(dim_headers)
    for col_idx in range(1, len(dim_headers) + 1):
        c = ws_dim.cell(row=1, column=col_idx)
        c.fill = ces_green
        c.font = header_font

    for st in students:
        ws_dim.append(
            [
                st.id,
                st.enrollment_code,
                st.full_name,
                st.grade_class,
                "Sim" if st.card_uid else "Não",
                st.card_uid or "",
                "Ativo" if st.is_active else "Inativo",
            ]
        )

    # --------------------------------------------------------------------------
    # Aba 4: Resumo_Turmas
    # --------------------------------------------------------------------------
    ws_cls = wb.create_sheet(title="Resumo_Turmas")
    cls_headers = [
        "school_date",
        "grade_class",
        "total_students",
        "attended_today",
        "currently_inside",
        "attendance_rate_pct",
    ]
    ws_cls.append(cls_headers)
    for col_idx in range(1, len(cls_headers) + 1):
        c = ws_cls.cell(row=1, column=col_idx)
        c.fill = ces_green
        c.font = header_font

    for c_item in cls_rows:
        ws_cls.append(
            [
                summary.school_date.isoformat(),
                c_item.grade_class,
                c_item.total_students,
                c_item.attended_today,
                c_item.currently_inside,
                c_item.attendance_rate,
            ]
        )

    for ws in (ws_fact, ws_dim, ws_cls):
        for col in ws.columns:
            letter = get_column_letter(col[0].column)
            max_len = max((len(str(cell.value or "")) for cell in col), default=12)
            ws.column_dimensions[letter].width = min(max(max_len + 3, 13), 38)
            for cell in col[1:]:
                cell.border = thin_border
                cell.fill = soft_bg

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


# ==============================================================================
# 3. ARQUIVO CONECTOR OFICIAL MICROSOFT POWER BI DESKTOP (.PBIDS)
# ==============================================================================
def generate_powerbi_pbids(feed_url: str) -> bytes:
    """
    Gera um arquivo .pbids oficial do Microsoft Power BI Desktop.
    Ao clicar duas vezes neste arquivo no Windows, o Power BI Desktop abre já
    apontando automaticamente para o endpoint Web CSV/JSON do sistema da escola!
    """
    pbids_doc = {
        "version": "0.1",
        "connections": [
            {
                "details": {
                    "protocol": "http",
                    "address": {
                        "url": feed_url,
                    },
                    "authentication": None,
                    "query": None,
                },
                "options": {},
                "mode": None,
            }
        ],
    }
    return json.dumps(pbids_doc, indent=2, ensure_ascii=False).encode("utf-8")

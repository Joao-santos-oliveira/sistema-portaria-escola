from datetime import UTC, date, datetime
import io
import json
from pathlib import Path
from typing import Any, Sequence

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
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.school_classes import pedagogical_sort_key
from app.models import (
    AccessEvent,
    AccessEventType,
    DailyClosingReport,
    PresencaAula,
    PresencaAulaOrigem,
    PresencaAulaStatus,
    Student,
)
from app.schemas import DashboardSummary, PeriodAnalyticsResponse
from app.services.export_service import EVENT_TYPE_PT

LOGO_PATH = Path(__file__).resolve().parent.parent / "assets" / "logo-ces.png"


def _to_local_dt(dt: datetime) -> datetime:
    settings = get_settings()
    aware = dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    return aware.astimezone(settings.school_tz)


def _compact_class_label(grade_class: str) -> str:
    """Rótulo curto e legível para o eixo X dos gráficos vetoriais (evita sobreposição com 16 turmas)."""
    s = (grade_class or "").strip()
    s = s.replace("Maternal ", "Mat. ")
    s = s.replace("Período", "Per.")
    s = s.replace(" Ano EF", " EF")
    s = s.replace(" Ano EM", " EM")
    s = s.replace(" Ano ", " ")
    return s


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
    # Legenda explícita de séries (Entradas / Saídas)
    flow_drawing.add(Rect(96 * mm, 52.8 * mm, 2.8 * mm, 2.8 * mm, fillColor=ces_green, strokeColor=None))
    flow_drawing.add(String(100 * mm, 53 * mm, "Entradas", fontName="Helvetica", fontSize=7, fillColor=slate_600))
    flow_drawing.add(Rect(116 * mm, 52.8 * mm, 2.8 * mm, 2.8 * mm, fillColor=sky_blue, strokeColor=None))
    flow_drawing.add(String(120 * mm, 53 * mm, "Saídas", fontName="Helvetica", fontSize=7, fillColor=slate_600))

    bc_flow = VerticalBarChart()
    bc_flow.x = 8 * mm
    bc_flow.y = 9 * mm
    bc_flow.width = 128 * mm
    bc_flow.height = 39 * mm
    entries_series = [p.entries for p in flow_points] or [0]
    exits_series = [p.exits for p in flow_points] or [0]
    bc_flow.data = [entries_series, exits_series]
    bc_flow.categoryAxis.categoryNames = [p.hour_label for p in flow_points] or ["07h"]
    bc_flow.categoryAxis.labels.fontName = "Helvetica"
    bc_flow.categoryAxis.labels.fontSize = 6.8
    bc_flow.valueAxis.valueMin = 0
    max_v = max([1, *entries_series, *exits_series])
    bc_flow.valueAxis.valueMax = max_v + max(1, int(max_v * 0.2))
    bc_flow.valueAxis.labels.fontSize = 7
    bc_flow.valueAxis.visibleGrid = True
    bc_flow.valueAxis.gridStrokeColor = slate_200
    bc_flow.valueAxis.gridStrokeWidth = 0.35
    bc_flow.bars[0].fillColor = ces_green
    bc_flow.bars[0].strokeColor = None
    bc_flow.bars[1].fillColor = sky_blue
    bc_flow.bars[1].strokeColor = None
    flow_drawing.add(bc_flow)

    # Gráfico de Presença por Turma (%) — Rótulos inclinados e compactos sem sobreposição
    cls_items = summary.class_attendance or []
    cls_drawing = Drawing(122 * mm, 58 * mm)
    cls_drawing.add(
        String(
            0,
            53 * mm,
            "Comparecimento por Turma (%)",
            fontName="Helvetica-Bold",
            fontSize=9.5,
            fillColor=slate_900,
        )
    )
    cls_drawing.add(Rect(88 * mm, 52.8 * mm, 2.8 * mm, 2.8 * mm, fillColor=ces_amber, strokeColor=None))
    cls_drawing.add(String(92 * mm, 53 * mm, "Frequência (%)", fontName="Helvetica", fontSize=7, fillColor=slate_600))

    bc_cls = VerticalBarChart()
    bc_cls.x = 9 * mm
    bc_cls.y = 14 * mm
    bc_cls.width = 110 * mm
    bc_cls.height = 34 * mm
    bc_cls.barSpacing = 1.5
    bc_cls.groupSpacing = 4
    bc_cls.data = [[c.attendance_rate for c in cls_items] or [0]]
    bc_cls.categoryAxis.categoryNames = (
        [_compact_class_label(c.grade_class) for c in cls_items] if cls_items else ["Geral"]
    )
    bc_cls.categoryAxis.labels.fontName = "Helvetica"
    bc_cls.categoryAxis.labels.fontSize = 6.3
    bc_cls.categoryAxis.labels.angle = 38
    bc_cls.categoryAxis.labels.boxAnchor = "ne"
    bc_cls.categoryAxis.labels.dx = -1
    bc_cls.categoryAxis.labels.dy = -2
    bc_cls.valueAxis.valueMin = 0
    bc_cls.valueAxis.valueMax = 100
    bc_cls.valueAxis.valueStep = 25
    bc_cls.valueAxis.labels.fontSize = 7
    bc_cls.valueAxis.visibleGrid = True
    bc_cls.valueAxis.gridStrokeColor = slate_200
    bc_cls.valueAxis.gridStrokeWidth = 0.35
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


# ==============================================================================
# 4. DASHBOARDS EXECUTIVOS POR PERÍODO (DIÁRIO, SEMANAL, MENSAL E ANUAL)
# ==============================================================================
GRANULARITY_PT = {
    "daily": "Diário",
    "weekly": "Semanal",
    "monthly": "Mensal",
    "annual": "Anual",
}


def generate_period_executive_pdf(analytics: PeriodAnalyticsResponse) -> bytes:
    """
    Gera Dashboard Executivo em PDF A4 Paisagem para recortes Semanal, Mensal,
    Anual ou Diário, com KPIs consolidados, gráficos vetoriais e ranking por turma.
    """
    buf = io.BytesIO()
    g_label = GRANULARITY_PT.get(analytics.granularity, analytics.granularity.title())
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
        title=f"Dashboard {g_label} - {analytics.period_label}",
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
        "CesPeriodTitle",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=15.5,
        leading=19,
        textColor=slate_900,
        spaceAfter=2,
    )
    sub_style = ParagraphStyle(
        "CesPeriodSub",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        leading=12,
        textColor=slate_600,
    )
    section_style = ParagraphStyle(
        "CesPeriodSec",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=10,
        leading=13,
        textColor=ces_green,
        spaceBefore=5,
        spaceAfter=3,
    )

    elements = []
    now_br = datetime.now(UTC).astimezone(get_settings().school_tz).strftime("%d/%m/%Y às %H:%M")

    header_left = [
        Paragraph(f"Dashboard Executivo {g_label} — {analytics.period_label}", title_style),
        Paragraph(
            f"Cooperativa Educacional Sarom (CES) • Período: "
            f"<b>{analytics.start_date.strftime('%d/%m/%Y')} a {analytics.end_date.strftime('%d/%m/%Y')}</b> "
            f"({analytics.school_days_in_period} dias letivos c/ registro) • Emitido em {now_br}",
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

    def _kpi_box(label: str, value: str, caption: str) -> Drawing:
        d = Drawing(51 * mm, 20 * mm)
        d.add(
            Rect(
                0,
                0,
                51 * mm,
                20 * mm,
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
                14.8 * mm,
                label.upper(),
                fontName="Helvetica-Bold",
                fontSize=6.8,
                fillColor=slate_600,
            )
        )
        d.add(
            String(
                4 * mm,
                7.5 * mm,
                value,
                fontName="Helvetica-Bold",
                fontSize=14.5,
                fillColor=slate_900,
            )
        )
        d.add(
            String(
                4 * mm,
                2.5 * mm,
                caption,
                fontName="Helvetica",
                fontSize=6.8,
                fillColor=slate_600,
            )
        )
        return d

    kpi_row = [
        _kpi_box(
            "Frequência Média",
            f"{analytics.avg_attendance_rate:.1f}%",
            f"{analytics.total_active_students} alunos ativos",
        ),
        _kpi_box(
            "Dias Letivos Ativos",
            str(analytics.school_days_in_period),
            f"Recorte {g_label}",
        ),
        _kpi_box(
            "Total de Entradas",
            str(analytics.total_entries),
            f"{analytics.total_manual_forgot_card} sem cartão",
        ),
        _kpi_box(
            "Total de Saídas",
            str(analytics.total_exits),
            f"{analytics.total_offline_synced} sync offline",
        ),
        _kpi_box(
            "Enganos Bloqueados",
            str(analytics.total_blocked_early_exits),
            "Proteção anti-saída precoce",
        ),
    ]
    kpi_table = Table([kpi_row], colWidths=[53.8 * mm] * 5)
    kpi_table.setStyle(TableStyle([("ALIGN", (0, 0), (-1, -1), "CENTER")]))
    elements.append(kpi_table)
    elements.append(Spacer(1, 5 * mm))

    # Gráficos Vetoriais
    series_pts = analytics.series or []
    flow_drawing = Drawing(140 * mm, 58 * mm)
    flow_drawing.add(
        String(
            0,
            53 * mm,
            f"Evolução de Entradas e Saídas ({analytics.period_label})",
            fontName="Helvetica-Bold",
            fontSize=9,
            fillColor=slate_900,
        )
    )
    flow_drawing.add(Rect(98 * mm, 52.8 * mm, 2.6 * mm, 2.6 * mm, fillColor=ces_green, strokeColor=None))
    flow_drawing.add(String(101.5 * mm, 53 * mm, "Entradas", fontName="Helvetica", fontSize=6.8, fillColor=slate_600))
    flow_drawing.add(Rect(117 * mm, 52.8 * mm, 2.6 * mm, 2.6 * mm, fillColor=sky_blue, strokeColor=None))
    flow_drawing.add(String(120.5 * mm, 53 * mm, "Saídas", fontName="Helvetica", fontSize=6.8, fillColor=slate_600))

    bc_series = VerticalBarChart()
    bc_series.x = 8 * mm
    dense_series = len(series_pts) > 12
    bc_series.y = 13 * mm if dense_series else 9 * mm
    bc_series.width = 128 * mm
    bc_series.height = 35 * mm if dense_series else 39 * mm
    ent_vals = [p.entries for p in series_pts] or [0]
    ext_vals = [p.exits for p in series_pts] or [0]
    bc_series.data = [ent_vals, ext_vals]
    bc_series.categoryAxis.categoryNames = [p.label for p in series_pts] or ["—"]
    bc_series.categoryAxis.labels.fontName = "Helvetica"
    bc_series.categoryAxis.labels.fontSize = 5.8 if dense_series else 7
    if dense_series:
        bc_series.categoryAxis.labels.angle = 38
        bc_series.categoryAxis.labels.boxAnchor = "ne"
        bc_series.categoryAxis.labels.dx = -1
        bc_series.categoryAxis.labels.dy = -2
    bc_series.valueAxis.valueMin = 0
    max_sv = max([1, *ent_vals, *ext_vals])
    bc_series.valueAxis.valueMax = max_sv + max(1, int(max_sv * 0.2))
    bc_series.valueAxis.labels.fontSize = 7
    bc_series.valueAxis.visibleGrid = True
    bc_series.valueAxis.gridStrokeColor = slate_200
    bc_series.valueAxis.gridStrokeWidth = 0.35
    bc_series.bars[0].fillColor = ces_green
    bc_series.bars[0].strokeColor = None
    bc_series.bars[1].fillColor = sky_blue
    bc_series.bars[1].strokeColor = None
    flow_drawing.add(bc_series)

    cls_items = analytics.class_breakdown or []
    cls_drawing = Drawing(122 * mm, 58 * mm)
    cls_drawing.add(
        String(
            0,
            53 * mm,
            "Frequência Média por Turma (%)",
            fontName="Helvetica-Bold",
            fontSize=9,
            fillColor=slate_900,
        )
    )
    cls_drawing.add(Rect(88 * mm, 52.8 * mm, 2.6 * mm, 2.6 * mm, fillColor=ces_amber, strokeColor=None))
    cls_drawing.add(String(91.5 * mm, 53 * mm, "Média (%)", fontName="Helvetica", fontSize=6.8, fillColor=slate_600))

    bc_cls = VerticalBarChart()
    bc_cls.x = 9 * mm
    bc_cls.y = 14 * mm
    bc_cls.width = 110 * mm
    bc_cls.height = 34 * mm
    bc_cls.barSpacing = 1.5
    bc_cls.groupSpacing = 4
    bc_cls.data = [[c.avg_attendance_rate for c in cls_items[:16]] or [0]]
    bc_cls.categoryAxis.categoryNames = (
        [_compact_class_label(c.grade_class) for c in cls_items[:16]] if cls_items else ["Geral"]
    )
    bc_cls.categoryAxis.labels.fontName = "Helvetica"
    bc_cls.categoryAxis.labels.fontSize = 6.3
    bc_cls.categoryAxis.labels.angle = 38
    bc_cls.categoryAxis.labels.boxAnchor = "ne"
    bc_cls.categoryAxis.labels.dx = -1
    bc_cls.categoryAxis.labels.dy = -2
    bc_cls.valueAxis.valueMin = 0
    bc_cls.valueAxis.valueMax = 100
    bc_cls.valueAxis.valueStep = 25
    bc_cls.valueAxis.labels.fontSize = 7
    bc_cls.valueAxis.visibleGrid = True
    bc_cls.valueAxis.gridStrokeColor = slate_200
    bc_cls.valueAxis.gridStrokeWidth = 0.35
    bc_cls.bars[0].fillColor = ces_amber
    bc_cls.bars[0].strokeColor = None
    cls_drawing.add(bc_cls)

    charts_tbl = Table([[flow_drawing, cls_drawing]], colWidths=[144 * mm, 125 * mm])
    charts_tbl.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    elements.append(charts_tbl)
    elements.append(Spacer(1, 3 * mm))

    elements.append(
        Paragraph("Desempenho por Turma & Destaques Operacionais do Período", section_style)
    )

    cls_rows = [["Turma", "Alunos", "Presenças Acum.", "Média (%)", "Sem Cartão"]]
    for c in cls_items[:8]:
        cls_rows.append(
            [
                c.grade_class,
                str(c.total_students),
                str(c.total_attendances),
                f"{c.avg_attendance_rate:.1f}%",
                str(c.manual_forgot_card_count),
            ]
        )
    if len(cls_rows) == 1:
        cls_rows.append(["Sem dados", "0", "0", "0.0%", "0"])

    t_cls = Table(cls_rows, colWidths=[36 * mm, 20 * mm, 30 * mm, 24 * mm, 24 * mm])
    t_cls.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), ces_green),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                ("ALIGN", (1, 0), (-1, -1), "CENTER"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, slate_50]),
                ("GRID", (0, 0), (-1, -1), 0.4, slate_200),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )

    obs_lines = []
    for obs in (analytics.observations or [])[:5]:
        obs_lines.append(
            Paragraph(
                f"• <b>[{obs.category}] {obs.title}:</b> {obs.detail}",
                ParagraphStyle(
                    "PeriodObs",
                    parent=sub_style,
                    fontSize=7.8,
                    leading=10.5,
                    spaceAfter=2.5,
                ),
            )
        )
    if not obs_lines:
        obs_lines.append(
            Paragraph("• Nenhuma observação registrada neste período.", sub_style)
        )

    bottom_tbl = Table([[t_cls, obs_lines]], colWidths=[140 * mm, 129 * mm])
    bottom_tbl.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    elements.append(bottom_tbl)

    doc.build(elements)
    return buf.getvalue()


def generate_period_executive_xlsx(
    analytics: PeriodAnalyticsResponse,
    events: Sequence[AccessEvent],
    students: Sequence[Student],
) -> bytes:
    """
    Gera pasta Excel (.xlsx) para recortes Diário, Semanal, Mensal ou Anual com:
    - Aba 1 'Dashboard Executivo': KPIs + 2 Gráficos Nativos do Excel;
    - Aba 2 'Serie_Periodo': Dados consolidados da curva temporal;
    - Aba 3 'Resumo_Turmas': Frequência consolidada da Ed. Infantil ao 3º EM;
    - Aba 4 'Fato_Movimentacoes' & Aba 5 'Dim_Alunos': Star-Schema pronto para Power BI.
    """
    wb = Workbook()
    g_label = GRANULARITY_PT.get(analytics.granularity, analytics.granularity.title())

    ces_green = PatternFill(start_color="1B6B3A", end_color="1B6B3A", fill_type="solid")
    soft_bg = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    kpi_bg = PatternFill(start_color="ECFDF5", end_color="ECFDF5", fill_type="solid")
    header_font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    title_font = Font(name="Calibri", size=14, bold=True, color="1B6B3A")
    kpi_val_font = Font(name="Calibri", size=15, bold=True, color="0F172A")
    kpi_lbl_font = Font(name="Calibri", size=9, bold=True, color="475569")
    thin_border = Border(
        left=Side(style="thin", color="E2E8F0"),
        right=Side(style="thin", color="E2E8F0"),
        top=Side(style="thin", color="E2E8F0"),
        bottom=Side(style="thin", color="E2E8F0"),
    )

    ws_dash = wb.active
    ws_dash.title = "Dashboard Executivo"
    ws_dash.views.sheetView[0].showGridLines = False

    ws_dash["B2"] = f"DASHBOARD {g_label.upper()} — {analytics.period_label}"
    ws_dash["B2"].font = title_font
    ws_dash["B3"] = (
        f"Cooperativa Educacional Sarom (CES) • {analytics.start_date.strftime('%d/%m/%Y')} "
        f"a {analytics.end_date.strftime('%d/%m/%Y')} ({analytics.school_days_in_period} dias letivos)"
    )
    ws_dash["B3"].font = Font(name="Calibri", size=10, italic=True, color="64748B")

    kpis = [
        ("B", "FREQUÊNCIA MÉDIA", f"{analytics.avg_attendance_rate:.1f}%"),
        ("D", "DIAS LETIVOS", analytics.school_days_in_period),
        ("F", "TOTAL ENTRADAS", analytics.total_entries),
        ("H", "TOTAL SAÍDAS", analytics.total_exits),
        ("J", "SEM CARTÃO RFID", analytics.total_manual_forgot_card),
    ]
    for col_letter, lbl, val in kpis:
        ws_dash[f"{col_letter}5"] = lbl
        ws_dash[f"{col_letter}5"].font = kpi_lbl_font
        ws_dash[f"{col_letter}5"].fill = kpi_bg
        ws_dash[f"{col_letter}5"].border = thin_border
        ws_dash[f"{col_letter}6"] = val
        ws_dash[f"{col_letter}6"].font = kpi_val_font
        ws_dash[f"{col_letter}6"].fill = kpi_bg
        ws_dash[f"{col_letter}6"].border = thin_border
        ws_dash.column_dimensions[col_letter].width = 20

    # Aba Serie_Periodo (e referência para o Gráfico 1)
    ws_ser = wb.create_sheet(title="Serie_Periodo")
    ws_ser.append(["Período", "Entradas", "Saídas", "Alunos Únicos", "Frequência (%)"])
    for col_idx in range(1, 6):
        ws_ser.cell(row=1, column=col_idx).fill = ces_green
        ws_ser.cell(row=1, column=col_idx).font = header_font

    for pt in analytics.series:
        ws_ser.append([pt.label, pt.entries, pt.exits, pt.unique_students, pt.attendance_rate])

    if analytics.series:
        c1 = BarChart()
        c1.type = "col"
        c1.style = 10
        c1.title = f"Movimentações — {analytics.period_label}"
        d_ref = Reference(ws_ser, min_col=2, min_row=1, max_col=3, max_row=1 + len(analytics.series))
        cat_ref = Reference(ws_ser, min_col=1, min_row=2, max_row=1 + len(analytics.series))
        c1.add_data(d_ref, titles_from_data=True)
        c1.set_categories(cat_ref)
        c1.width = 16
        c1.height = 10
        ws_dash.add_chart(c1, "B8")

    # Aba Resumo_Turmas (e referência para o Gráfico 2)
    ws_cls = wb.create_sheet(title="Resumo_Turmas")
    ws_cls.append(
        ["Turma", "Alunos Matriculados", "Presenças Acumuladas", "Frequência Média (%)", "Passagens Sem Cartão"]
    )
    for col_idx in range(1, 6):
        ws_cls.cell(row=1, column=col_idx).fill = ces_green
        ws_cls.cell(row=1, column=col_idx).font = header_font

    for c_item in analytics.class_breakdown:
        ws_cls.append(
            [
                c_item.grade_class,
                c_item.total_students,
                c_item.total_attendances,
                c_item.avg_attendance_rate,
                c_item.manual_forgot_card_count,
            ]
        )

    if analytics.class_breakdown:
        c2 = BarChart()
        c2.type = "col"
        c2.style = 11
        c2.title = "Frequência Média por Turma (%)"
        d_ref2 = Reference(
            ws_cls, min_col=4, min_row=1, max_col=4, max_row=1 + len(analytics.class_breakdown)
        )
        cat_ref2 = Reference(
            ws_cls, min_col=1, min_row=2, max_row=1 + len(analytics.class_breakdown)
        )
        c2.add_data(d_ref2, titles_from_data=True)
        c2.set_categories(cat_ref2)
        c2.width = 14
        c2.height = 10
        ws_dash.add_chart(c2, "G8")

    # Aba Fato_Movimentacoes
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
        "is_manual_forgot_card",
        "is_offline_sync",
        "observation",
    ]
    ws_fact.append(fact_headers)
    for col_idx in range(1, len(fact_headers) + 1):
        ws_fact.cell(row=1, column=col_idx).fill = ces_green
        ws_fact.cell(row=1, column=col_idx).font = header_font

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
                1 if ev.is_manual_entry else 0,
                1 if ev.is_offline_sync else 0,
                ev.observation or "",
            ]
        )

    # Aba Dim_Alunos
    ws_dim = wb.create_sheet(title="Dim_Alunos")
    dim_headers = ["student_id", "enrollment_code", "full_name", "grade_class", "has_rfid_card", "card_uid", "is_active"]
    ws_dim.append(dim_headers)
    for col_idx in range(1, len(dim_headers) + 1):
        ws_dim.cell(row=1, column=col_idx).fill = ces_green
        ws_dim.cell(row=1, column=col_idx).font = header_font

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

    for ws in (ws_ser, ws_cls, ws_fact, ws_dim):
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
# 5. RELATÓRIO PDF DE FECHAMENTO DIÁRIO POR TURMA (18h — PORTARIA + 14 SALAS)
# ==============================================================================
async def build_and_store_daily_closing_report(
    db: AsyncSession,
    target_date: date,
) -> tuple[bytes, dict[str, Any]]:
    """
    Item 15: Consolida o Fechamento do Dia às 18h por turma (faltas gerais, atrasos
    em sala, presenças sem cartão, saídas antecipadas autorizadas e saídas não
    registradas), gera um PDF vetorial A4 e salva em `daily_closing_reports`.
    """
    active_students = list(
        (
            await db.execute(
                select(Student)
                .where(Student.is_active.is_(True))
                .order_by(Student.grade_class, Student.full_name)
            )
        )
        .scalars()
        .all()
    )
    day_events = list(
        (
            await db.execute(
                select(AccessEvent)
                .options(selectinload(AccessEvent.student))
                .where(
                    AccessEvent.school_date == target_date,
                    AccessEvent.is_ignored.is_(False),
                )
                .order_by(AccessEvent.occurred_at.asc(), AccessEvent.id.asc())
            )
        )
        .scalars()
        .all()
    )
    day_presencas = list(
        (
            await db.execute(
                select(PresencaAula)
                .options(
                    selectinload(PresencaAula.student),
                    selectinload(PresencaAula.grade_horaria),
                )
                .where(PresencaAula.school_date == target_date)
                .order_by(PresencaAula.occurred_at.asc(), PresencaAula.id.asc())
            )
        )
        .scalars()
        .all()
    )

    gate_present_ids: set[int] = set()
    gate_inside_ids: set[int] = set()
    auto_closed_ids: set[int] = set()
    manual_gate_ids: set[int] = set()
    authorized_exits: list[tuple[str, str, str]] = []

    for ev in day_events:
        if not ev.student_id:
            continue
        if ev.event_type == AccessEventType.ENTRY:
            gate_present_ids.add(ev.student_id)
            gate_inside_ids.add(ev.student_id)
            if ev.is_manual_entry:
                manual_gate_ids.add(ev.student_id)
        elif ev.event_type == AccessEventType.EXIT:
            gate_present_ids.add(ev.student_id)
            gate_inside_ids.discard(ev.student_id)
            if getattr(ev, "auto_closed", False):
                auto_closed_ids.add(ev.student_id)
            if getattr(ev, "authorized_by", None) and ev.student:
                authorized_exits.append(
                    (
                        ev.student.grade_class,
                        ev.student.full_name,
                        f"{_to_local_dt(ev.occurred_at).strftime('%H:%M')} (por {ev.authorized_by})",
                    )
                )

    class_present_ids: set[int] = set()
    late_records_by_student: set[int] = set()
    manual_class_ids: set[int] = set()

    for p in day_presencas:
        if not p.student_id:
            continue
        if p.status in (PresencaAulaStatus.PRESENT, PresencaAulaStatus.LATE):
            class_present_ids.add(p.student_id)
        if p.status == PresencaAulaStatus.LATE:
            late_records_by_student.add(p.student_id)
        if p.origem == PresencaAulaOrigem.MANUAL_COORDENACAO:
            manual_class_ids.add(p.student_id)

    any_present_ids = gate_present_ids | class_present_ids
    no_card_ids = manual_gate_ids | manual_class_ids
    missing_exit_ids = gate_inside_ids | auto_closed_ids

    by_class: dict[str, list[Student]] = {}
    for st in active_students:
        by_class.setdefault(st.grade_class, []).append(st)

    ordered_classes = sorted(by_class.keys(), key=pedagogical_sort_key)

    # Montagem do PDF A4 Retrato por Turma
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
        title=f"Fechamento Diário por Turma - {target_date}",
    )

    ces_green = colors.HexColor("#14532D")
    slate_900 = colors.HexColor("#0F172A")
    slate_600 = colors.HexColor("#475569")
    slate_200 = colors.HexColor("#E2E8F0")
    slate_50 = colors.HexColor("#F8FAFC")

    styles = getSampleStyleSheet()
    title_st = ParagraphStyle(
        "CloseTitle",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=14,
        leading=18,
        textColor=slate_900,
    )
    sub_st = ParagraphStyle(
        "CloseSub",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.5,
        leading=11,
        textColor=slate_600,
    )
    sec_st = ParagraphStyle(
        "CloseSec",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=10,
        leading=13,
        textColor=ces_green,
        spaceBefore=7,
        spaceAfter=3,
    )
    cell_st = ParagraphStyle(
        "CloseCell",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=7.8,
        leading=10,
        textColor=slate_900,
    )

    date_br = target_date.strftime("%d/%m/%Y")
    now_br = datetime.now(UTC).astimezone(get_settings().school_tz).strftime("%d/%m/%Y às %H:%M")

    story: list[Any] = []
    hdr_left = [
        Paragraph("Relatório de Fechamento Diário por Turma", title_st),
        Paragraph(
            f"Cooperativa Educacional Sarom (CES) • Data Letiva: <b>{date_br}</b> • Emitido em {now_br}",
            sub_st,
        ),
    ]
    if LOGO_PATH.exists():
        logo_img = RLImage(str(LOGO_PATH), width=28 * mm, height=13 * mm, kind="proportional")
        hdr_tbl = Table([[hdr_left, logo_img]], colWidths=[150 * mm, 32 * mm])
    else:
        hdr_tbl = Table([[hdr_left]], colWidths=[182 * mm])
    hdr_tbl.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    story.append(hdr_tbl)
    story.append(Spacer(1, 4 * mm))

    total_enrolled = len(active_students)
    total_present = sum(1 for s in active_students if s.id in any_present_ids)
    total_absent = total_enrolled - total_present
    total_late = sum(1 for s in active_students if s.id in late_records_by_student)
    total_no_card = sum(1 for s in active_students if s.id in no_card_ids)
    total_missing_exit = sum(1 for s in active_students if s.id in missing_exit_ids)

    kpi_rows = [
        [
            "Matriculados",
            "Presentes",
            "Faltas no Dia",
            "Com Atraso",
            "Sem Cartão",
            "Saída Não Registrada",
        ],
        [
            str(total_enrolled),
            str(total_present),
            str(total_absent),
            str(total_late),
            str(total_no_card),
            str(total_missing_exit),
        ],
    ]
    kpi_tbl = Table(kpi_rows, colWidths=[30.3 * mm] * 6)
    kpi_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), ces_green),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), 8),
                ("BACKGROUND", (0, 1), (-1, 1), slate_50),
                ("FONTNAME", (0, 1), (-1, 1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 1), (-1, 1), 11),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("GRID", (0, 0), (-1, -1), 0.5, slate_200),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(kpi_tbl)
    story.append(Spacer(1, 4 * mm))

    # Tabela Consolidada por Turma
    story.append(Paragraph("1. Resumo Consolidado por Turma", sec_st))
    cls_table_rows: list[list[Any]] = [
        [
            "Turma",
            "Matric.",
            "Pres.",
            "Faltas",
            "Atrasos",
            "Sem Cartão",
            "Saída s/ Leitura",
        ]
    ]
    detail_blocks: list[list[Any]] = []

    for cls_name in ordered_classes:
        sts = by_class[cls_name]
        c_absent = [s.full_name for s in sts if s.id not in any_present_ids]
        c_late = [s.full_name for s in sts if s.id in late_records_by_student]
        c_nocard = [s.full_name for s in sts if s.id in no_card_ids]
        c_noexit = [s.full_name for s in sts if s.id in missing_exit_ids]
        c_pres_cnt = len(sts) - len(c_absent)

        cls_table_rows.append(
            [
                cls_name,
                str(len(sts)),
                str(c_pres_cnt),
                str(len(c_absent)),
                str(len(c_late)),
                str(len(c_nocard)),
                str(len(c_noexit)),
            ]
        )

        if c_absent or c_late or c_nocard or c_noexit:
            detail_blocks.append(
                [
                    Paragraph(f"<b>{cls_name}</b> ({c_pres_cnt}/{len(sts)} presentes)", cell_st),
                    Paragraph(", ".join(c_absent) if c_absent else "—", cell_st),
                    Paragraph(", ".join(c_late) if c_late else "—", cell_st),
                    Paragraph(", ".join(c_nocard) if c_nocard else "—", cell_st),
                    Paragraph(", ".join(c_noexit) if c_noexit else "—", cell_st),
                ]
            )

    cls_tbl = Table(
        cls_table_rows,
        colWidths=[42 * mm, 22 * mm, 22 * mm, 22 * mm, 22 * mm, 26 * mm, 26 * mm],
    )
    cls_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), ces_green),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("ALIGN", (1, 0), (-1, -1), "CENTER"),
                ("ALIGN", (0, 0), (0, -1), "LEFT"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, slate_50]),
                ("GRID", (0, 0), (-1, -1), 0.4, slate_200),
                ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
            ]
        )
    )
    story.append(cls_tbl)

    if authorized_exits:
        story.append(Paragraph("2. Saídas Antecipadas Autorizadas no Dia", sec_st))
        auth_rows = [["Turma", "Aluno", "Horário e Autorização"]] + [
            [t, n, info] for t, n, info in authorized_exits
        ]
        auth_tbl = Table(auth_rows, colWidths=[38 * mm, 74 * mm, 70 * mm])
        auth_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), ces_green),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("GRID", (0, 0), (-1, -1), 0.4, slate_200),
                    ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
                ]
            )
        )
        story.append(auth_tbl)

    if detail_blocks:
        story.append(PageBreak())
        story.append(
            Paragraph(
                f"Detalhamento Nominal de Ocorrências por Turma ({date_br})", sec_st
            )
        )
        det_header = [
            [
                Paragraph("<b>Turma</b>", cell_st),
                Paragraph("<b>Faltas</b>", cell_st),
                Paragraph("<b>Atrasos</b>", cell_st),
                Paragraph("<b>Sem Cartão</b>", cell_st),
                Paragraph("<b>Saída Não Reg.</b>", cell_st),
            ]
        ]
        det_tbl = Table(
            det_header + detail_blocks,
            colWidths=[28 * mm, 46 * mm, 36 * mm, 36 * mm, 36 * mm],
            repeatRows=1,
        )
        det_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), slate_200),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("GRID", (0, 0), (-1, -1), 0.4, slate_200),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, slate_50]),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(det_tbl)

    doc.build(story)
    pdf_bytes = buf.getvalue()

    summary_meta: dict[str, Any] = {
        "school_date": target_date.isoformat(),
        "total_enrolled": total_enrolled,
        "total_present": total_present,
        "total_absent": total_absent,
        "total_late": total_late,
        "total_no_card": total_no_card,
        "total_missing_exit": total_missing_exit,
        "authorized_early_exits": len(authorized_exits),
    }

    existing_rep = (
        await db.execute(
            select(DailyClosingReport).where(
                DailyClosingReport.school_date == target_date
            )
        )
    ).scalar_one_or_none()
    if existing_rep is None:
        db.add(
            DailyClosingReport(
                school_date=target_date,
                generated_at=datetime.now(UTC),
                pdf_content=pdf_bytes,
                summary=summary_meta,
            )
        )
    else:
        existing_rep.generated_at = datetime.now(UTC)
        existing_rep.pdf_content = pdf_bytes
        existing_rep.summary = summary_meta

    await db.commit()
    return pdf_bytes, summary_meta

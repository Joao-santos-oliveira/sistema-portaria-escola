"""
Catálogo pedagógico oficial de segmentos e turmas escolares (Educação Infantil ao 3º Ano EM)
para ordenação consistente em listagens, gráficos, PDFs e Power BI.
"""

from typing import Final

SCHOOL_STAGE_CATALOG: Final[list[dict[str, object]]] = [
    {
        "stage_id": "INFANTIL",
        "stage_label": "Educação Infantil",
        "classes": [
            "Maternal I",
            "Maternal II",
            "1º Período",
            "2º Período",
        ],
    },
    {
        "stage_id": "FUND_I",
        "stage_label": "Ensino Fundamental I",
        "classes": [
            "1º Ano EF",
            "2º Ano EF",
            "3º Ano EF",
            "4º Ano EF",
            "5º Ano EF",
        ],
    },
    {
        "stage_id": "FUND_II",
        "stage_label": "Ensino Fundamental II",
        "classes": [
            "6º Ano EF",
            "7º Ano EF",
            "8º Ano EF",
            "9º Ano EF",
        ],
    },
    {
        "stage_id": "MEDIO",
        "stage_label": "Ensino Médio",
        "classes": [
            "1º Ano EM",
            "2º Ano EM",
            "3º Ano EM",
        ],
    },
]

STANDARD_CLASSES_ORDERED: Final[list[str]] = [
    cls_name
    for stage in SCHOOL_STAGE_CATALOG
    for cls_name in stage["classes"]  # type: ignore[union-attr]
]

_CLASS_RANK: Final[dict[str, int]] = {
    name.lower(): idx for idx, name in enumerate(STANDARD_CLASSES_ORDERED)
}


def pedagogical_sort_key(grade_class: str) -> tuple[int, str]:
    """
    Ordena turmas na sequência escolar natural (Educação Infantil -> 1º ao 9º EF -> 1º ao 3º EM),
    suportando também variações com sufixo de turma (ex.: '6º Ano A', '1º Ano EM B').
    """
    cleaned = (grade_class or "").strip()
    low = cleaned.lower()

    if low in _CLASS_RANK:
        return (_CLASS_RANK[low], low)

    # Heurística para subturmas ou nomenclaturas próximas
    if "berç" in low or "berc" in low:
        return (-1, low)
    if "maternal i" in low and "ii" not in low:
        return (0, low)
    if "maternal ii" in low or "maternal 2" in low:
        return (1, low)
    if "1º período" in low or "1o periodo" in low or "infantil iv" in low or "pré i" in low:
        return (2, low)
    if "2º período" in low or "2o periodo" in low or "infantil v" in low or "pré ii" in low:
        return (3, low)

    # Ensino Médio (checado antes de Fundamental caso tenha 'em' ou 'série em')
    if "em" in low.split() or "ensino médio" in low or "médio" in low:
        for yr in (1, 2, 3):
            if f"{yr}º" in low or f"{yr}ª" in low or f"{yr}o" in low or low.startswith(str(yr)):
                return (12 + yr, low)
        return (16, low)

    # Ensino Fundamental (1º ao 9º Ano)
    for yr in range(1, 10):
        if f"{yr}º ano" in low or f"{yr}o ano" in low:
            return (3 + yr, low)

    return (99, low)

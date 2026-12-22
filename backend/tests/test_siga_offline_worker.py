from types import SimpleNamespace
from datetime import date
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.models import SigaSyncStatus
from app.core.config import Settings
from app.workers.siga_sync import process_siga_sync_log


@pytest.mark.asyncio
async def test_offline_worker_links_and_dry_run(tmp_path):
    links = tmp_path / "links.json"
    links.write_text(
        '{"classes":[{"turma_local_id":"A","disciplina_local_id":"Geo",'
        '"siga_turma_id":"131","siga_disciplina_id":"8"}],"students":{"42":"161"}}',
        encoding="utf-8",
    )
    presence = SimpleNamespace(school_date=date(2026, 8, 24), siga_sync_status=None)
    row = SimpleNamespace(
        id=1, student_id=42, status=SigaSyncStatus.PENDING, attempts=0,
        presenca_aula=presence, grade_horaria=SimpleNamespace(turma="A", disciplina="Geo"),
    )
    result = MagicMock()
    result.scalar_one_or_none.return_value = row
    db = MagicMock()
    db.execute = AsyncMock(return_value=result)
    db.scalar = AsyncMock(return_value=None)
    db.commit = AsyncMock()
    output = await process_siga_sync_log(db, 1, settings=Settings(SIGA_LINKS_FILE=str(links)))
    assert output.status == SigaSyncStatus.DRY_RUN
    assert output.request_payload["siga_aluno_id"] == "161"
    assert output.idempotency_key == "siga:2026-08-24:t3:131:d1:8:s42"


@pytest.mark.asyncio
async def test_offline_worker_missing_link(tmp_path):
    presence = SimpleNamespace(school_date=date(2026, 8, 24), siga_sync_status=None)
    row = SimpleNamespace(
        id=1, student_id=42, status=SigaSyncStatus.PENDING, attempts=0,
        presenca_aula=presence, grade_horaria=SimpleNamespace(turma="A", disciplina="Geo"),
    )
    result = MagicMock()
    result.scalar_one_or_none.return_value = row
    db = MagicMock()
    db.execute = AsyncMock(return_value=result)
    db.commit = AsyncMock()
    output = await process_siga_sync_log(db, 1, settings=Settings(SIGA_LINKS_FILE=str(tmp_path / "missing")))
    assert output.status == SigaSyncStatus.FAILED_REVIEW
    assert presence.siga_sync_status == SigaSyncStatus.FAILED_REVIEW

@pytest.mark.asyncio
async def test_example_links_resolve_last_student():
    from pathlib import Path

    links_file = Path(__file__).resolve().parents[2] / "docs/siga_fixtures/academic_links.json"
    presence = SimpleNamespace(school_date=date(2026, 5, 14), siga_sync_status=None)
    row = SimpleNamespace(
        id=1, student_id=15, status=SigaSyncStatus.PENDING, attempts=0,
        presenca_aula=presence, grade_horaria=SimpleNamespace(turma="3ª Série A", disciplina="GEOGRAFIA"),
    )
    result = MagicMock()
    result.scalar_one_or_none.return_value = row
    db = MagicMock()
    db.execute = AsyncMock(return_value=result)
    db.scalar = AsyncMock(return_value=None)
    db.commit = AsyncMock()
    output = await process_siga_sync_log(db, 1, settings=Settings(SIGA_LINKS_FILE=str(links_file)))
    assert output.status == SigaSyncStatus.DRY_RUN
    assert output.request_payload["siga_aluno_id"] == "88"

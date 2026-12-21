from dataclasses import dataclass
from datetime import UTC, datetime
import logging
import re
from typing import Any

import httpx

from app.core.config import Settings, get_settings
from app.models import GradeHoraria, PresencaAula, Student, SyncSigaLog

logger = logging.getLogger(__name__)

CSRF_INPUT_RE = re.compile(
    r'name=["\']csrfmiddlewaretoken["\']\s+value=["\']([^"\']+)["\']',
    re.IGNORECASE,
)


class SigaTransientError(RuntimeError):
    """Erro transitório de rede ou HTTP 5xx/429 elegível para retry com backoff exponencial."""


@dataclass(slots=True)
class SigaDeliveryOutcome:
    ok: bool
    is_dry_run: bool
    retryable: bool
    http_status: int | None
    endpoint: str
    request_payload: dict[str, Any]
    response_summary: str | None = None
    error_message: str | None = None


class SigaActivesoftClient:
    """
    Cliente HTTP direto assíncrono (`httpx`) para lançamento de presença no diário do
    portal SIGA Activesoft (ex.: `https://vps12.activesoft.com.br/1435`) usando credencial
    de coordenação, sem automação visual lenta de navegador.

    Arquitetura modular preparada para ajuste imediato dos seletores/campos mapeados via
    DevTools da escola:
    - Suporta extração automática de cookie/input CSRF (`csrftoken` / `csrfmiddlewaretoken`)
      típico de portais Django/Activesoft, além de autenticação JSON/Form;
    - Reaproveita cookies de sessão e refaz login automaticamente em `401/403`;
    - Respeita `SIGA_DRY_RUN=True` para homologação segura sem gravar em produção antes da hora.
    """

    def __init__(
        self,
        settings: Settings | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.transport = transport
        self._cookies = httpx.Cookies()
        self._authenticated = False

    @property
    def base_url(self) -> str:
        return self.settings.SIGA_BASE_URL.rstrip("/")

    def build_attendance_payload(
        self,
        *,
        log: SyncSigaLog,
        presenca: PresencaAula,
        student: Student,
        grade: GradeHoraria,
    ) -> dict[str, Any]:
        """
        Constrói o payload padronizado de lançamento de frequência para o SIGA Activesoft.
        Quando os endpoints definitivos do portal `1435` forem inspecionados via DevTools,
        basta ajustar as chaves deste dicionário em um único lugar.
        """
        occ_utc = (
            presenca.occurred_at
            if presenca.occurred_at.tzinfo
            else presenca.occurred_at.replace(tzinfo=UTC)
        )
        occ_local = occ_utc.astimezone(self.settings.school_tz)

        return {
            "idempotency_key": log.idempotency_key,
            "data_aula": presenca.school_date.isoformat(),
            "hora_leitura": occ_local.strftime("%H:%M:%S"),
            "matricula_aluno": student.enrollment_code,
            "aluno_nome": student.full_name,
            "turma": grade.turma,
            "siga_turma_id": grade.siga_turma_id or grade.turma,
            "siga_diario_id": grade.siga_diario_id or f"{grade.turma}:{grade.disciplina}",
            "disciplina": grade.disciplina,
            "horario_aula_inicio": grade.hora_inicio.strftime("%H:%M"),
            "horario_aula_fim": grade.hora_fim.strftime("%H:%M"),
            "situacao_frequencia": "P",  # Presente (mesmo se chegou com atraso tolerado)
            "atraso": presenca.status.value == "LATE",
            "origem": "CES_RFID_125KHZ_AUTOMATICO",
        }

    async def _authenticate(self, client: httpx.AsyncClient) -> None:
        login_url = f"{self.base_url}/{self.settings.SIGA_LOGIN_PATH.lstrip('/')}"
        csrf_token: str | None = None

        # Passo 1: GET opcional na página de login para coletar cookie de sessão / CSRF
        try:
            pre_resp = await client.get(login_url)
            csrf_token = pre_resp.cookies.get("csrftoken")
            if not csrf_token:
                match = CSRF_INPUT_RE.search(pre_resp.text)
                if match:
                    csrf_token = match.group(1)
        except httpx.HTTPError as exc:
            raise SigaTransientError(f"Falha de rede ao acessar login do SIGA: {exc}") from exc

        form_data: dict[str, str] = {
            "username": self.settings.SIGA_COORD_USERNAME,
            "login": self.settings.SIGA_COORD_USERNAME,
            "password": self.settings.SIGA_COORD_PASSWORD,
            "senha": self.settings.SIGA_COORD_PASSWORD,
        }
        headers = {
            "Referer": login_url,
            "X-Requested-With": "XMLHttpRequest",
        }
        if csrf_token:
            form_data["csrfmiddlewaretoken"] = csrf_token
            headers["X-CSRFToken"] = csrf_token

        try:
            resp = await client.post(login_url, data=form_data, headers=headers)
        except httpx.HTTPError as exc:
            raise SigaTransientError(f"Erro de transporte HTTP no login SIGA: {exc}") from exc

        if resp.status_code >= 500 or resp.status_code == 429:
            raise SigaTransientError(
                f"Portal SIGA indisponível no login (HTTP {resp.status_code})."
            )
        if resp.status_code in (401, 403):
            raise PermissionError(
                f"Credenciais de coordenação recusadas pelo SIGA (HTTP {resp.status_code})."
            )

        self._cookies.update(client.cookies)
        self._authenticated = True

    async def send_attendance(
        self,
        *,
        log: SyncSigaLog,
        presenca: PresencaAula,
        student: Student,
        grade: GradeHoraria,
    ) -> SigaDeliveryOutcome:
        target_url = f"{self.base_url}/{self.settings.SIGA_ATTENDANCE_PATH.lstrip('/')}"
        payload = self.build_attendance_payload(
            log=log, presenca=presenca, student=student, grade=grade
        )

        # Modo DRY_RUN ou SIGA desabilitado: audita payload completo sem tráfego externo real
        if not self.settings.SIGA_ENABLED or self.settings.SIGA_DRY_RUN:
            return SigaDeliveryOutcome(
                ok=True,
                is_dry_run=True,
                retryable=False,
                http_status=200,
                endpoint=target_url,
                request_payload=payload,
                response_summary=(
                    "DRY_RUN ativo: payload validado localmente e pronto para envio ao SIGA Activesoft."
                ),
            )

        if not self.settings.SIGA_COORD_USERNAME or not self.settings.SIGA_COORD_PASSWORD:
            return SigaDeliveryOutcome(
                ok=False,
                is_dry_run=False,
                retryable=False,
                http_status=None,
                endpoint=target_url,
                request_payload=payload,
                error_message="Credenciais SIGA_COORD_USERNAME / SIGA_COORD_PASSWORD não configuradas.",
            )

        async with httpx.AsyncClient(
            timeout=self.settings.SIGA_TIMEOUT_SECONDS,
            cookies=self._cookies,
            follow_redirects=True,
            transport=self.transport,
        ) as client:
            try:
                if not self._authenticated:
                    await self._authenticate(client)

                headers: dict[str, str] = {
                    "Idempotency-Key": log.idempotency_key,
                    "Referer": self.base_url,
                }
                csrf_cookie = client.cookies.get("csrftoken")
                if csrf_cookie:
                    headers["X-CSRFToken"] = csrf_cookie

                resp = await client.post(target_url, json=payload, headers=headers)

                # Se a sessão expirou no servidor, renova 1 vez automaticamente
                if resp.status_code in (401, 403):
                    self._authenticated = False
                    await self._authenticate(client)
                    csrf_cookie = client.cookies.get("csrftoken")
                    if csrf_cookie:
                        headers["X-CSRFToken"] = csrf_cookie
                    resp = await client.post(target_url, json=payload, headers=headers)

            except SigaTransientError as exc:
                return SigaDeliveryOutcome(
                    ok=False,
                    is_dry_run=False,
                    retryable=True,
                    http_status=None,
                    endpoint=target_url,
                    request_payload=payload,
                    error_message=str(exc)[:400],
                )
            except PermissionError as exc:
                return SigaDeliveryOutcome(
                    ok=False,
                    is_dry_run=False,
                    retryable=False,
                    http_status=401,
                    endpoint=target_url,
                    request_payload=payload,
                    error_message=str(exc)[:400],
                )
            except httpx.HTTPError as exc:
                return SigaDeliveryOutcome(
                    ok=False,
                    is_dry_run=False,
                    retryable=True,
                    http_status=None,
                    endpoint=target_url,
                    request_payload=payload,
                    error_message=f"Erro de conexão com SIGA: {exc}"[:400],
                )

            excerpt = (resp.text or "").strip()[:400]
            if 200 <= resp.status_code < 300:
                return SigaDeliveryOutcome(
                    ok=True,
                    is_dry_run=False,
                    retryable=False,
                    http_status=resp.status_code,
                    endpoint=target_url,
                    request_payload=payload,
                    response_summary=excerpt or "HTTP 2xx OK",
                )

            is_transient = resp.status_code >= 500 or resp.status_code in (408, 429)
            return SigaDeliveryOutcome(
                ok=False,
                is_dry_run=False,
                retryable=is_transient,
                http_status=resp.status_code,
                endpoint=target_url,
                request_payload=payload,
                response_summary=excerpt,
                error_message=f"Falha HTTP {resp.status_code} ao lançar presença no SIGA.",
            )

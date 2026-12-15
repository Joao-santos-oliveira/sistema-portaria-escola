#!/usr/bin/env python3
"""
Simulador CLI de Leitor RFID 125 kHz (EM4100) — Cooperativa Educacional Sarom (CES)

Modos de operação:
1. `tap`: Simula a aproximação imediata de um cartão RFID 125 kHz (com fallback automático
   para memória local `.offline_buffer.json` se a API estiver inacessível ou `--offline`).
2. `flush`: Descarrega o buffer local offline acumulado para a nuvem preservando `occurred_at`
   e `event_id` originais (idempotente).
3. `outage-demo`: Executa uma demonstração completa e realista de:
   - leituras matinais durante queda de internet (guardadas em buffer offline),
   - retorno da internet com leituras ao vivo de saída chegando PRIMEIRO ao servidor,
   - sincronização posterior do buffer matinal atrasado (fora de ordem) + teste de reenvio
     duplicado, provando o recálculo cronológico automático de Entrada/Saída!
4. `stream`: Simula fluxo contínuo de alunos passando pela portaria em tempo real.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import random
import sys
import time
import uuid
from zoneinfo import ZoneInfo

import httpx

DEFAULT_API_URL = os.getenv("PORTARIA_API_URL", "http://localhost:8000")
DEFAULT_DEVICE_CODE = os.getenv("DEFAULT_DEVICE_ID", "portaria-principal-01")
DEFAULT_DEVICE_TOKEN = os.getenv("DEFAULT_DEVICE_TOKEN", "ces-device-token-portaria-01")
DEFAULT_TZ = ZoneInfo(os.getenv("SCHOOL_TIMEZONE", "America/Sao_Paulo"))
DEFAULT_BUFFER_PATH = Path(__file__).resolve().parent / ".offline_buffer.json"

# Cartões EM4100 de demonstração pré-cadastrados no bootstrap de desenvolvimento
SAMPLE_CARDS = [
    ("0005432101", "Ana Clara Ferreira (6º Ano A)"),
    ("0005432102", "Lucas Gabriel Oliveira (6º Ano A)"),
    ("0005432103", "Sofia Mendes Costa (7º Ano A)"),
    ("0005432104", "Pedro Henrique Alves (7º Ano A)"),
    ("0005432105", "Helena Ribeiro Silveira (8º Ano A)"),
    ("0005432106", "Miguel Augusto Castro (8º Ano A)"),
    ("0005432107", "Laura Beatriz Rezende (9º Ano A)"),
]


class LocalFlashBuffer:
    """Imita a memória flash interna não-volátil de um coletor RFID offline."""

    def __init__(self, path: Path = DEFAULT_BUFFER_PATH) -> None:
        self.path = path

    def load(self) -> list[dict]:
        if not self.path.exists():
            return []
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return []

    def save(self, items: list[dict]) -> None:
        self.path.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")

    def append(self, event: dict) -> int:
        items = self.load()
        items.append(event)
        self.save(items)
        return len(items)

    def clear(self) -> None:
        if self.path.exists():
            self.path.unlink()


def _headers(token: str, device_code: str) -> dict[str, str]:
    return {
        "X-Device-Token": token,
        "X-Device-Code": device_code,
        "Content-Type": "application/json",
    }


def _build_read_payload(
    card_uid: str,
    occurred_at: datetime | None = None,
    event_id: str | None = None,
    is_offline_sync: bool = False,
) -> dict:
    ts = (occurred_at or datetime.now(DEFAULT_TZ)).astimezone(DEFAULT_TZ)
    return {
        "event_id": event_id or f"sim-{uuid.uuid4().hex[:18]}",
        "card_uid": card_uid,
        "occurred_at": ts.isoformat(),
        "is_offline_sync": is_offline_sync,
        "metadata": {"simulator": "ces-rfid-125khz-em4100"},
    }


def send_events(
    api_url: str,
    token: str,
    device_code: str,
    events: list[dict],
) -> dict:
    url = f"{api_url.rstrip('/')}/api/v1/ingest/events"
    with httpx.Client(timeout=10.0) as client:
        response = client.post(
            url,
            headers=_headers(token, device_code),
            json={"device_code": device_code, "events": events},
        )
        response.raise_for_status()
        return response.json()


def _print_ingest_result(resp: dict) -> None:
    print(
        f"  -> Recebidos: {resp['total_received']} | "
        f"Novos: {resp['processed']} | "
        f"Idempotentes: {resp['duplicates_idempotent']} | "
        f"Dias recalculados: {resp['recalculated_days']}"
    )
    for item in resp.get("results", []):
        student_label = item.get("student_name") or "Cartão Não Associado"
        grade_label = f" [{item['grade_class']}]" if item.get("grade_class") else ""
        recalc_tag = " (RECALCULADO CRONOLOGICAMENTE)" if item.get("recalculated_day") else ""
        print(
            f"     [{item['status'].upper()}] UID={item['card_uid']} | "
            f"Tipo={item.get('event_type')} | {student_label}{grade_label}{recalc_tag}"
        )


def cmd_tap(args: argparse.Namespace) -> int:
    buffer = LocalFlashBuffer(Path(args.buffer_file))
    occ = (
        datetime.fromisoformat(args.occurred_at)
        if args.occurred_at
        else datetime.now(DEFAULT_TZ)
    )
    event = _build_read_payload(
        card_uid=args.card,
        occurred_at=occ,
        event_id=args.event_id,
        is_offline_sync=args.offline,
    )

    if args.offline:
        event["is_offline_sync"] = True
        total = buffer.append(event)
        print(
            f"[MODO OFFLINE] Leitura gravada na memória flash local ({total} pendentes): "
            f"UID={event['card_uid']} em {event['occurred_at']}"
        )
        return 0

    try:
        print(f"[BEEP 125kHz] Enviando leitura ao vivo UID={args.card} ...")
        resp = send_events(args.api_url, args.token, args.device_code, [event])
        _print_ingest_result(resp)
        return 0
    except httpx.HTTPError as exc:
        event["is_offline_sync"] = True
        total = buffer.append(event)
        print(
            f"[QUEDA DE REDE DETECTADA] ({exc}). "
            f"Evento salvo no buffer offline local ({total} pendentes) com horário original {event['occurred_at']}!"
        )
        return 0


def cmd_flush(args: argparse.Namespace) -> int:
    buffer = LocalFlashBuffer(Path(args.buffer_file))
    pending = buffer.load()
    if not pending:
        print("[SYNC] Buffer offline vazio — nada a sincronizar.")
        return 0

    for item in pending:
        item["is_offline_sync"] = True

    print(f"[SYNC] Enviando lote de {len(pending)} evento(s) retidos offline para {args.api_url}...")
    try:
        resp = send_events(args.api_url, args.token, args.device_code, pending)
        _print_ingest_result(resp)
        if not args.keep_buffer:
            buffer.clear()
            print("[SYNC] Buffer local limpo após confirmação da nuvem.")
        return 0
    except httpx.HTTPError as exc:
        print(f"[ERRO SYNC] Falha ao sincronizar buffer ({exc}). Eventos preservados localmente.")
        return 1


def cmd_outage_demo(args: argparse.Namespace) -> int:
    """
    Simula um cenário completo de dia letivo com queda de internet na entrada,
    leituras fora de ordem na saída, ruído de proximidade e cartão novo desconhecido.
    """
    now = datetime.now(DEFAULT_TZ)
    t_entry_ana = now - timedelta(hours=4, minutes=20)
    t_entry_ana_noise = t_entry_ana + timedelta(seconds=8)
    t_entry_lucas = now - timedelta(hours=4, minutes=15)
    t_exit_ana_live = now - timedelta(minutes=10)
    t_unknown_card = now - timedelta(minutes=2)

    print("=" * 78)
    print("DEMONSTRAÇÃO DE RESILIÊNCIA OFFLINE E RECÁLCULO CRONOLÓGICO — PORTARIA CES")
    print("=" * 78)

    # 1. Buffer offline retido durante queda de internet pela manhã
    offline_events = [
        _build_read_payload(
            "0005432101", occurred_at=t_entry_ana, event_id=f"demo-off-ana-1-{now.strftime('%H%M%S')}", is_offline_sync=True
        ),
        _build_read_payload(
            "0005432101", occurred_at=t_entry_ana_noise, event_id=f"demo-off-ana-noise-{now.strftime('%H%M%S')}", is_offline_sync=True
        ),
        _build_read_payload(
            "0005432102", occurred_at=t_entry_lucas, event_id=f"demo-off-lucas-1-{now.strftime('%H%M%S')}", is_offline_sync=True
        ),
    ]
    print(
        f"\n[ETAPA 1] Internet indisponível na entrada! 3 leituras armazenadas na flash local "
        f"({t_entry_ana.strftime('%H:%M')} - {t_entry_lucas.strftime('%H:%M')})."
    )

    # 2. Internet voltou na saída, mas a leitura ao vivo de Ana Clara chega ANTES do sync offline!
    live_exit_ana = _build_read_payload(
        "0005432101", occurred_at=t_exit_ana_live, event_id=f"demo-live-ana-exit-{now.strftime('%H%M%S')}"
    )
    print(
        f"\n[ETAPA 2] Internet restabelecida! Ana Clara passa o cartão na saída ({t_exit_ana_live.strftime('%H:%M')}) "
        "ANTES do descarregamento do buffer matinal:"
    )
    resp_live = send_events(args.api_url, args.token, args.device_code, [live_exit_ana])
    _print_ingest_result(resp_live)

    # 3. Agora o leitor descarrega o lote offline matinal fora de ordem
    print("\n[ETAPA 3] Descarregando lote offline matinal atrasado (eventos fora de ordem):")
    resp_sync = send_events(args.api_url, args.token, args.device_code, offline_events)
    _print_ingest_result(resp_sync)

    # 4. Reenvia o mesmo pacote offline para provar idempotência
    print("\n[ETAPA 4] Reenviando o MESMO pacote offline (teste de retry/idempotência):")
    resp_dup = send_events(args.api_url, args.token, args.device_code, offline_events)
    _print_ingest_result(resp_dup)

    # 5. Simula um cartão novo recém-comprado ainda sem vínculo para testar captura rápida no painel
    new_card_hex = f"00F9{random.randint(1000, 9999)}"
    print(f"\n[ETAPA 5] Encostando cartão novo não cadastrado ({new_card_hex}) para captura no painel:")
    resp_unk = send_events(
        args.api_url,
        args.token,
        args.device_code,
        [_build_read_payload(new_card_hex, occurred_at=t_unknown_card)],
    )
    _print_ingest_result(resp_unk)

    print("\n[CONCLUÍDO] Verifique o Dashboard Web da Portaria para visualizar os estados atualizados!")
    return 0


def cmd_stream(args: argparse.Namespace) -> int:
    print(
        f"[STREAM 125kHz] Iniciando simulação contínua ({args.count} leituras a cada {args.interval}s)..."
    )
    for idx in range(1, args.count + 1):
        card_uid, label = random.choice(SAMPLE_CARDS)
        print(f"\n[{idx}/{args.count}] Passagem simulada: {label} (Cartão {card_uid})")
        ev = _build_read_payload(card_uid=card_uid)
        try:
            resp = send_events(args.api_url, args.token, args.device_code, [ev])
            _print_ingest_result(resp)
        except httpx.HTTPError as exc:
            print(f"  [ERRO REDE] {exc}")
        if idx < args.count:
            time.sleep(args.interval)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Simulador CLI de Leitor RFID 125 kHz (EM4100) — Portaria CES Sarom"
    )
    parser.add_argument("--api-url", default=DEFAULT_API_URL, help="URL base do backend FastAPI")
    parser.add_argument("--device-code", default=DEFAULT_DEVICE_CODE, help="Código do dispositivo")
    parser.add_argument("--token", default=DEFAULT_DEVICE_TOKEN, help="Token X-Device-Token")
    parser.add_argument(
        "--buffer-file",
        default=str(DEFAULT_BUFFER_PATH),
        help="Arquivo JSON para simular memória flash offline",
    )

    sub = parser.add_subparsers(dest="command", required=True)

    p_tap = sub.add_parser("tap", help="Simula leitura única de um cartão RFID 125 kHz")
    p_tap.add_argument("--card", required=True, help="UID do cartão (decimal EM4100 ou HEX)")
    p_tap.add_argument("--occurred-at", default=None, help="Timestamp ISO-8601 opcional")
    p_tap.add_argument("--event-id", default=None, help="ID externo opcional para testar idempotência")
    p_tap.add_argument(
        "--offline",
        action="store_true",
        help="Força gravação no buffer offline local sem enviar agora",
    )
    p_tap.set_defaults(func=cmd_tap)

    p_flush = sub.add_parser("flush", help="Sincroniza o buffer local offline com a nuvem")
    p_flush.add_argument("--keep-buffer", action="store_true", help="Não apaga o buffer após envio")
    p_flush.set_defaults(func=cmd_flush)

    p_demo = sub.add_parser(
        "outage-demo",
        help="Executa roteiro completo de queda de rede, eventos fora de ordem e idempotência",
    )
    p_demo.set_defaults(func=cmd_outage_demo)

    p_stream = sub.add_parser("stream", help="Envia leituras aleatórias em tempo real")
    p_stream.add_argument("--count", type=int, default=6, help="Quantidade de leituras")
    p_stream.add_argument("--interval", type=float, default=2.0, help="Intervalo em segundos")
    p_stream.set_defaults(func=cmd_stream)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""
Agente Passivo das 14 Salas de Aula (`kiosk-sala`) — CES Sarom
Leitores USB de mesa RFID 125 kHz (EM4001 / EM4100 / TK4100 — USB HID Keyboard Emulator)

Características:
- Roda silenciosamente em segundo plano nos PCs das 14 salas, sem exigir login de professor.
- Envia leituras para `POST /api/v1/salas/leitura` autenticadas por `X-Device-Token`.
- Resiliência offline completa: se o Wi-Fi/internet da sala cair, armazena atomicamente
  cada leitura em `.offline_buffer_<sala_id>.json` com o timestamp exato da passagem e
  sincroniza em lote automaticamente em background quando a conexão retorna.
- Modos suportados:
  * `listen-stdin`: lê continuamente linhas do leitor USB HID (padrão universal Windows/Linux);
  * `listen-evdev`: lê diretamente do device `/dev/input/...` no Linux sem exigir foco de janela;
  * `tap`: envia (ou grava offline) uma leitura avulsa de teste;
  * `flush`: força o descarregamento imediato do buffer local;
  * `simulate-14`: simula passagens nas 14 salas para homologação rápida.
"""

from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from zoneinfo import ZoneInfo

try:
    import httpx  # type: ignore[import-not-found]
except ImportError:
    httpx = None  # Fallback transparente para urllib.request da stdlib!


class KioskNetworkError(RuntimeError):
    """Erro transitório de transporte HTTP/rede no agente kiosk-sala."""

DEFAULT_API_URL = os.getenv("PORTARIA_API_URL", "http://localhost:8000")
DEFAULT_SALA_ID = os.getenv("SALA_ID", "sala-08")
DEFAULT_DEVICE_CODE = os.getenv("CLASSROOM_DEVICE_CODE", "salas-usb-hid-hub")
DEFAULT_DEVICE_TOKEN = os.getenv("CLASSROOM_DEVICE_TOKEN", "ces-device-token-salas-usb-01")
DEFAULT_TZ = ZoneInfo(os.getenv("SCHOOL_TIMEZONE", "America/Sao_Paulo"))
FLUSH_INTERVAL = float(os.getenv("FLUSH_INTERVAL_SECONDS", "15"))

# Mapa básico de keycodes Linux evdev para dígitos/hex de leitores USB HID 125 kHz
EVDEV_KEYMAP: dict[int, str] = {
    2: "1", 3: "2", 4: "3", 5: "4", 6: "5",
    7: "6", 8: "7", 9: "8", 10: "9", 11: "0",
    30: "A", 48: "B", 46: "C", 32: "D", 18: "E", 33: "F",
}
EVDEV_ENTER_CODES = {28, 96}


class AtomicClassroomBuffer:
    """Fila persistente atômica em disco para leituras offline da sala de aula."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()

    def load(self) -> list[dict]:
        with self._lock:
            if not self.path.exists():
                return []
            try:
                return json.loads(self.path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                return []

    def _save_unlocked(self, items: list[dict]) -> None:
        tmp_path = self.path.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp_path.replace(self.path)

    def append(self, event: dict) -> int:
        with self._lock:
            items: list[dict] = []
            if self.path.exists():
                try:
                    items = json.loads(self.path.read_text(encoding="utf-8"))
                except json.JSONDecodeError:
                    items = []
            items.append(event)
            self._save_unlocked(items)
            return len(items)

    def remove_sent_ids(self, sent_event_ids: set[str]) -> int:
        with self._lock:
            if not self.path.exists():
                return 0
            try:
                items = json.loads(self.path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                return 0
            remaining = [it for it in items if it.get("event_id") not in sent_event_ids]
            if remaining:
                self._save_unlocked(remaining)
            else:
                self.path.unlink(missing_ok=True)
            return len(remaining)


def build_classroom_event(
    sala_id: str,
    card_uid: str,
    occurred_at: datetime | None = None,
    event_id: str | None = None,
    is_offline_sync: bool = False,
) -> dict:
    ts = (occurred_at or datetime.now(DEFAULT_TZ)).astimezone(DEFAULT_TZ)
    return {
        "event_id": event_id or f"kiosk-{sala_id}-{uuid.uuid4().hex[:16]}",
        "sala_id": sala_id,
        "card_uid": card_uid.strip(),
        "timestamp": ts.isoformat(),
        "is_offline_sync": is_offline_sync,
    }


def post_readings(
    api_url: str,
    token: str,
    device_code: str,
    sala_id: str,
    events: list[dict],
) -> dict:
    url = f"{api_url.rstrip('/')}/api/v1/salas/leitura"
    headers = {
        "X-Device-Token": token,
        "X-Device-Code": device_code,
        "Content-Type": "application/json",
    }
    payload = events[0] if len(events) == 1 else {"sala_id": sala_id, "events": events}
    if httpx is not None:
        try:
            with httpx.Client(timeout=8.0) as client:
                resp = client.post(url, headers=headers, json=payload)
                resp.raise_for_status()
                return resp.json()
        except httpx.HTTPError as exc:
            raise KioskNetworkError(str(exc)) from exc

    raw_body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=raw_body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=8.0) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise KioskNetworkError(str(exc)) from exc


def flush_offline_buffer(
    buffer: AtomicClassroomBuffer,
    api_url: str,
    token: str,
    device_code: str,
    sala_id: str,
) -> int:
    pending = buffer.load()
    if not pending:
        return 0
    for ev in pending:
        ev["is_offline_sync"] = True

    resp = post_readings(api_url, token, device_code, sala_id, pending)
    sent_ids = {str(ev["event_id"]) for ev in pending}
    rem = buffer.remove_sent_ids(sent_ids)
    print(
        f"[KIOSK SYNC {sala_id}] {len(pending)} evento(s) sincronizados "
        f"(novos={resp.get('registered')}, restantes={rem}).",
        flush=True,
    )
    return len(pending)


def handle_card_scan(
    raw_uid: str,
    *,
    sala_id: str,
    api_url: str,
    token: str,
    device_code: str,
    buffer: AtomicClassroomBuffer,
    force_offline: bool = False,
) -> None:
    cleaned = raw_uid.strip()
    if len(cleaned) < 4:
        return

    ev = build_classroom_event(
        sala_id=sala_id,
        card_uid=cleaned,
        is_offline_sync=force_offline,
    )
    if force_offline:
        queued = buffer.append(ev)
        print(f"[OFFLINE {sala_id}] Cartão {cleaned} salvo em disco ({queued} na fila).", flush=True)
        return

    try:
        resp = post_readings(api_url, token, device_code, sala_id, [ev])
        item = resp["results"][0]
        st_name = item.get("student_name") or "Cartão Desconhecido"
        disc = item.get("disciplina") or "Sem aula vigente"
        print(
            f"[BEEP {sala_id}] UID={item['card_uid']} -> {item['attendance_status']} "
            f"| {st_name} | {disc} | SIGA={'SIM' if item.get('siga_queued') else 'NÃO'}",
            flush=True,
        )
    except KioskNetworkError as exc:
        ev["is_offline_sync"] = True
        queued = buffer.append(ev)
        print(
            f"[REDE INDISPONÍVEL {sala_id}] ({exc}) -> Salvo em buffer local ({queued} pendentes).",
            flush=True,
        )


def start_background_flusher(
    stop_event: threading.Event,
    buffer: AtomicClassroomBuffer,
    api_url: str,
    token: str,
    device_code: str,
    sala_id: str,
) -> threading.Thread:
    def _loop() -> None:
        while not stop_event.wait(FLUSH_INTERVAL):
            try:
                flush_offline_buffer(buffer, api_url, token, device_code, sala_id)
            except KioskNetworkError:
                pass

    t = threading.Thread(target=_loop, daemon=True, name="kiosk-offline-flusher")
    t.start()
    return t


def cmd_listen_stdin(args: argparse.Namespace) -> int:
    buf = AtomicClassroomBuffer(Path(args.buffer_file))
    stop_ev = threading.Event()
    start_background_flusher(
        stop_ev, buf, args.api_url, args.token, args.device_code, args.sala_id
    )
    print(
        f"[KIOSK {args.sala_id}] Escutando leitor USB HID 125 kHz (stdin)... Ctrl+C para sair.",
        flush=True,
    )
    try:
        for line in sys.stdin:
            code = line.strip()
            if code:
                handle_card_scan(
                    code,
                    sala_id=args.sala_id,
                    api_url=args.api_url,
                    token=args.token,
                    device_code=args.device_code,
                    buffer=buf,
                )
    except KeyboardInterrupt:
        pass
    finally:
        stop_ev.set()
    return 0


def cmd_listen_evdev(args: argparse.Namespace) -> int:
    """
    Captura direta via Linux input subsystem (`/dev/input/by-id/...`) em struct binário puro
    (sem depender de pacotes C externos!), permitindo que o leitor USB HID funcione em background
    mesmo quando o professor está com outra janela aberta no projetor da sala!
    """
    import struct

    dev_path = Path(args.device_path)
    if not dev_path.exists():
        print(f"[ERRO] Dispositivo USB HID '{dev_path}' não encontrado.", file=sys.stderr)
        return 1

    buf = AtomicClassroomBuffer(Path(args.buffer_file))
    stop_ev = threading.Event()
    start_background_flusher(
        stop_ev, buf, args.api_url, args.token, args.device_code, args.sala_id
    )

    event_fmt = "llHHi"
    event_size = struct.calcsize(event_fmt)
    current_chars: list[str] = []

    print(f"[KIOSK EVDEV {args.sala_id}] Lendo diretamente de {dev_path} ...", flush=True)
    try:
        with dev_path.open("rb") as f:
            while True:
                raw = f.read(event_size)
                if not raw or len(raw) < event_size:
                    break
                _, _, ev_type, ev_code, ev_val = struct.unpack(event_fmt, raw)
                # EV_KEY == 1, key_down == 1
                if ev_type == 1 and ev_val == 1:
                    if ev_code in EVDEV_ENTER_CODES:
                        uid_str = "".join(current_chars)
                        current_chars.clear()
                        if uid_str:
                            handle_card_scan(
                                uid_str,
                                sala_id=args.sala_id,
                                api_url=args.api_url,
                                token=args.token,
                                device_code=args.device_code,
                                buffer=buf,
                            )
                    elif ev_code in EVDEV_KEYMAP:
                        current_chars.append(EVDEV_KEYMAP[ev_code])
    except KeyboardInterrupt:
        pass
    finally:
        stop_ev.set()
    return 0


def cmd_listen_winhook(args: argparse.Namespace) -> int:
    """
    Captura global no Windows (hook WH_KEYBOARD_LL via ctypes, sem dependências):
    funciona em segundo plano sem janela em foco. Diferencia o leitor RFID da digitação
    humana pela rajada: >= 8 teclas com intervalo < 60 ms terminadas em Enter.
    """
    if sys.platform != "win32":
        print("[ERRO] listen-winhook só funciona no Windows (use listen-evdev no Linux).", file=sys.stderr)
        return 1
    import ctypes
    from ctypes import wintypes
    import queue

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    wh_keyboard_ll, wm_keydown, wm_syskeydown = 13, 0x0100, 0x0104
    burst_gap = float(os.getenv("HID_BURST_GAP_SECONDS", "0.06"))

    class KBDLLHOOKSTRUCT(ctypes.Structure):
        _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD), ("flags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    lresult = ctypes.c_ssize_t
    hookproc = ctypes.WINFUNCTYPE(lresult, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
    user32.SetWindowsHookExW.argtypes = [ctypes.c_int, hookproc, wintypes.HINSTANCE, wintypes.DWORD]
    user32.SetWindowsHookExW.restype = wintypes.HHOOK
    user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
    user32.CallNextHookEx.restype = lresult
    kernel32.GetModuleHandleW.restype = wintypes.HMODULE

    scans: "queue.Queue[str]" = queue.Queue()
    chars: list[str] = []
    last_ts = [0.0]

    def _proc(n_code: int, w_param: int, l_param: int) -> int:
        if n_code == 0 and w_param in (wm_keydown, wm_syskeydown):
            vk = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents.vkCode
            now = time.monotonic()
            if now - last_ts[0] > burst_gap:
                chars.clear()
            last_ts[0] = now
            if 0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x46:
                chars.append(chr(vk))
            elif 0x60 <= vk <= 0x69:
                chars.append(chr(vk - 0x30))
            elif vk == 0x0D:
                code = "".join(chars)
                chars.clear()
                if len(code) >= 8:
                    scans.put(code)
        return user32.CallNextHookEx(None, n_code, w_param, l_param)

    callback = hookproc(_proc)
    hook = user32.SetWindowsHookExW(wh_keyboard_ll, callback, kernel32.GetModuleHandleW(None), 0)
    if not hook:
        print(f"[ERRO] SetWindowsHookExW falhou ({ctypes.get_last_error()}).", file=sys.stderr)
        return 1

    buf = AtomicClassroomBuffer(Path(args.buffer_file))
    stop_ev = threading.Event()
    start_background_flusher(stop_ev, buf, args.api_url, args.token, args.device_code, args.sala_id)

    def _consumer() -> None:
        while not stop_ev.is_set():
            try:
                code = scans.get(timeout=1)
            except queue.Empty:
                continue
            handle_card_scan(code, sala_id=args.sala_id, api_url=args.api_url, token=args.token,
                             device_code=args.device_code, buffer=buf)

    threading.Thread(target=_consumer, daemon=True, name="kiosk-winhook-consumer").start()
    print(f"[KIOSK WINHOOK {args.sala_id}] Capturando leitor USB HID em segundo plano...", flush=True)
    msg = wintypes.MSG()
    try:
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
    finally:
        stop_ev.set()
        user32.UnhookWindowsHookEx(hook)
    return 0


def cmd_tap(args: argparse.Namespace) -> int:
    buf = AtomicClassroomBuffer(Path(args.buffer_file))
    if args.timestamp:
        ev = build_classroom_event(
            sala_id=args.sala_id,
            card_uid=args.card,
            occurred_at=datetime.fromisoformat(args.timestamp),
            is_offline_sync=args.offline,
        )
        if args.offline:
            cnt = buf.append(ev)
            print(f"[OFFLINE {args.sala_id}] Salvo em buffer ({cnt} pendentes).")
            return 0
        resp = post_readings(args.api_url, args.token, args.device_code, args.sala_id, [ev])
        print(json.dumps(resp, indent=2, ensure_ascii=False))
        return 0

    handle_card_scan(
        args.card,
        sala_id=args.sala_id,
        api_url=args.api_url,
        token=args.token,
        device_code=args.device_code,
        buffer=buf,
        force_offline=args.offline,
    )
    return 0


def cmd_flush(args: argparse.Namespace) -> int:
    buf = AtomicClassroomBuffer(Path(args.buffer_file))
    sent = flush_offline_buffer(
        buf, args.api_url, args.token, args.device_code, args.sala_id
    )
    if sent == 0:
        print(f"[KIOSK {args.sala_id}] Buffer offline vazio.")
    return 0


def cmd_simulate_14(args: argparse.Namespace) -> int:
    sample = [
        ("sala-01", "0005432101"),
        ("sala-04", "0005432102"),
        ("sala-07", "0005432103"),
        ("sala-08", "0005432104"),
        ("sala-10", "0005432105"),
        ("sala-12", "0005432106"),
        ("sala-13", "0005432107"),
    ]
    buf = AtomicClassroomBuffer(Path(args.buffer_file))
    for sala_code, card in sample:
        handle_card_scan(
            card,
            sala_id=sala_code,
            api_url=args.api_url,
            token=args.token,
            device_code=args.device_code,
            buffer=buf,
        )
        time.sleep(0.3)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Agente Resiliente USB HID 125 kHz das 14 Salas — CES Sarom"
    )
    p.add_argument("--api-url", "--api", dest="api_url", default=DEFAULT_API_URL)
    p.add_argument("--sala-id", "--sala", dest="sala_id", default=DEFAULT_SALA_ID)
    p.add_argument("--device-code", default=DEFAULT_DEVICE_CODE)
    p.add_argument("--token", default=DEFAULT_DEVICE_TOKEN)
    p.add_argument(
        "--buffer-file",
        default=None,
    )

    sub = p.add_subparsers(dest="command", required=True)

    s_stdin = sub.add_parser("listen-stdin", help="Escuta contínua via entrada padrão USB HID")
    s_stdin.set_defaults(func=cmd_listen_stdin)

    s_ev = sub.add_parser("listen-evdev", help="Escuta direta /dev/input no Linux sem foco")
    s_ev.add_argument("--device-path", required=True, help="Ex: /dev/input/by-id/usb-rfid-event-kbd")
    s_ev.set_defaults(func=cmd_listen_evdev)

    s_wh = sub.add_parser("listen-winhook", help="Captura global em segundo plano no Windows")
    s_wh.set_defaults(func=cmd_listen_winhook)

    s_tap = sub.add_parser("tap", help="Simula leitura de cartão em uma sala")
    s_tap.add_argument("--card", required=True)
    s_tap.add_argument("--timestamp", default=None)
    s_tap.add_argument("--offline", action="store_true")
    s_tap.set_defaults(func=cmd_tap)

    s_flush = sub.add_parser("flush", help="Sincroniza o buffer offline local da sala")
    s_flush.set_defaults(func=cmd_flush)

    s_sim = sub.add_parser("simulate-14", help="Dispara leituras de demonstração nas salas")
    s_sim.set_defaults(func=cmd_simulate_14)
    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if not args.buffer_file:
        args.buffer_file = str(
            Path(__file__).resolve().parent / f".offline_buffer_{args.sala_id}.json"
        )
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())

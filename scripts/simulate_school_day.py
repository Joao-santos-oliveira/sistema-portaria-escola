#!/usr/bin/env python3
"""
Simulador de Dia Letivo Completo & Stress Offline — CES Sarom (somente stdlib).

Usa os serviços REAIS da stack local:
  portaria  -> POST {base}/hikvision/events   (portaria-gateway, JSON e XML do DS-K1T804BEF)
  salas     -> kiosk-sala/kiosk_agent.py (buffer offline .offline_buffer_*.json + flush) -> /api/v1/salas/leitura
  SIGA      -> fila SyncSigaLog processada pelo Celery (SIGA_DRY_RUN=True)

Pré-requisito: python3 scripts/seed_and_validate.py seed
Uso:          python3 scripts/simulate_school_day.py [--date 2026-12-21] [--seed 1435]
"""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import random
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from sarom_common import (  # noqa: E402
    DEFAULT_CLASSROOM_DEVICE,
    DEFAULT_CLASSROOM_TOKEN,
    SaromApi,
    turma_to_sala_and_shift,
)


class _OfflineSalaBuffer:
    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> list[dict]:
        if not self.path.exists():
            return []
        return json.loads(self.path.read_text(encoding="utf-8"))

    def _save_unlocked(self, items: list[dict]) -> None:
        self.path.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")

    def append(self, ev: dict) -> None:
        items = self.load()
        items.append(ev)
        self._save_unlocked(items)


def _build_classroom_event(sala_id: str, card_uid: str, occurred_at: datetime) -> dict:
    return {
        "event_id": f"web-{sala_id}-{int(occurred_at.timestamp())}-{card_uid}",
        "sala_id": sala_id,
        "card_uid": card_uid,
        "timestamp": occurred_at.isoformat(),
        "is_offline_sync": False,
    }


def _post_sala_readings(api: SaromApi, sala_id: str, events: list[dict]) -> dict:
    payload = events[0] if len(events) == 1 else {"sala_id": sala_id, "events": events}
    return api.post(
        "/api/v1/salas/leitura",
        payload,
        headers={
            "X-Device-Token": DEFAULT_CLASSROOM_TOKEN,
            "X-Device-Code": DEFAULT_CLASSROOM_DEVICE,
        },
        auth=False,
    )

HIK_DEVICE_ID = "DS-K1T804BEF-SIM"
OUTAGE_SALAS = ("sala-05", "sala-09", "sala-13")
OUTAGE_START, OUTAGE_END = "07:00", "07:15"  # 15 min de queda (3 salas + portaria)
TZ = "-03:00"


@dataclass
class Tap:
    hhmmss: str
    sala: str
    card: str
    student_id: int
    kind: str  # present | late | mismatch_wrong | mismatch_fix | dup_second


@dataclass
class DayPlan:
    absent: list[dict] = field(default_factory=list)
    present: list[dict] = field(default_factory=list)
    gate_live: list[tuple[str, dict]] = field(default_factory=list)      # (hh:mm:ss, aluno)
    gate_offline: list[tuple[str, dict]] = field(default_factory=list)   # durante a queda
    gate_dup: list[dict] = field(default_factory=list)                   # 2º toque < 45s
    recalc: list[dict] = field(default_factory=list)                     # leitura ao vivo 11:50 antes do flush
    taps: list[Tap] = field(default_factory=list)
    no_class_tap: list[dict] = field(default_factory=list)
    late: list[dict] = field(default_factory=list)
    mismatch: list[dict] = field(default_factory=list)
    class_dup: list[dict] = field(default_factory=list)

    def expected(self) -> dict[str, int]:
        valid = len(self.present) - len(self.no_class_tap)
        return {
            "portaria_entradas": len(self.present),
            "portaria_saidas_recalculadas": len(self.recalc),
            "portaria_duplicadas": len(self.gate_dup),
            "dentro_da_escola_ao_final": len(self.present) - len(self.recalc),
            "presencas_validas_aula": valid,
            "atrasos_late": len(self.late),
            "presentes_no_horario": valid - len(self.late),
            "class_mismatch": len(self.mismatch),
            "toques_repetidos_sala": len(self.class_dup),
            "alertas_portaria_x_sala": len([s for s in self.no_class_tap if s not in self.recalc]),
            "fila_siga": valid,
        }


def _t(base: str, add_seconds: int) -> str:
    h, m = map(int, base.split(":")[:2])
    return (datetime(2000, 1, 1, h, m) + timedelta(seconds=add_seconds)).strftime("%H:%M:%S")


def in_outage(hhmmss: str) -> bool:
    return OUTAGE_START <= hhmmss[:5] < OUTAGE_END


def build_day_plan(students: list[dict], seed: int = 1435, absent_n: int = 20) -> DayPlan:
    """Função pura (testável): decide quem falta, atrasa, erra de sala, etc."""
    rng = random.Random(seed)
    turma_map = turma_to_sala_and_shift()
    pool = [s for s in students if s.get("card_uid") and s["grade_class"] in turma_map]
    pool.sort(key=lambda s: s["enrollment_code"])
    rng.shuffle(pool)

    plan = DayPlan()
    plan.absent = pool[:absent_n]
    plan.present = pool[absent_n:]
    morning = [s for s in plan.present if turma_map[s["grade_class"]][1] == "manha"]
    morning_regular = [s for s in morning if turma_map[s["grade_class"]][0] not in OUTAGE_SALAS]

    taken: set[int] = set()

    def pick(source: list[dict], n: int) -> list[dict]:
        chosen = [s for s in source if s["id"] not in taken][:n]
        taken.update(s["id"] for s in chosen)
        return chosen

    plan.no_class_tap = pick(morning_regular, 5)
    plan.mismatch = pick(morning_regular, 3)
    plan.late = pick(plan.present, 15)
    plan.class_dup = pick(plan.present, 3)
    gate_outage = pick(morning_regular, 12)
    plan.recalc = gate_outage[:10]
    plan.gate_dup = [s for s in plan.present if s["id"] not in taken][:3]

    for s in plan.present:
        sala, shift = turma_map[s["grade_class"]]
        base_gate = "06:30" if shift == "manha" else "12:30"
        base_class = "06:52" if shift == "manha" else "12:52"
        if s in gate_outage:
            plan.gate_offline.append((_t(OUTAGE_START, rng.randint(0, 14 * 60)), s))
        else:
            plan.gate_live.append((_t(base_gate, rng.randint(0, 28 * 60)), s))

        if s in plan.no_class_tap:
            continue
        if s in plan.late:
            late_base = "07:18" if shift == "manha" else "13:18"
            plan.taps.append(Tap(_t(late_base, rng.randint(0, 17 * 60)), sala, s["card_uid"], s["id"], "late"))
            continue
        if s in plan.mismatch:
            wrong = rng.choice([x for x in turma_map.values() if x[1] == "manha" and x[0] != sala and x[0] not in OUTAGE_SALAS])[0]
            plan.taps.append(Tap(_t("07:03", rng.randint(0, 60)), wrong, s["card_uid"], s["id"], "mismatch_wrong"))
            plan.taps.append(Tap(_t("07:08", rng.randint(0, 60)), sala, s["card_uid"], s["id"], "mismatch_fix"))
            continue
        hh = _t(base_class, rng.randint(0, 20 * 60))
        if s in gate_outage and hh < _t(OUTAGE_START, 0):
            hh = _t(OUTAGE_START, rng.randint(0, 11 * 60))  # entrou durante a queda -> chega à sala depois
        plan.taps.append(Tap(hh, sala, s["card_uid"], s["id"], "present"))
        if s in plan.class_dup:
            plan.taps.append(Tap(_t(hh[:5], int(hh[6:]) + 20), sala, s["card_uid"], s["id"], "dup_second"))

    plan.taps.sort(key=lambda t: t.hhmmss)
    return plan


# ------------------------------------------------------------------------------
# Execução contra a stack real
# ------------------------------------------------------------------------------
def gate_json(card: str, iso: str, serial: int, offline: bool = False) -> dict:
    return {"major": 5, "minor": 1, "cardNo": card, "time": iso, "serialNo": serial,
            "deviceSN": HIK_DEVICE_ID, "is_offline_sync": offline}


def send_gate_live(api: SaromApi, card: str, iso: str, serial: int, as_xml: bool) -> dict:
    if as_xml:
        xml = (
            '<?xml version="1.0" encoding="UTF-8"?><EventNotificationAlert>'
            f"<deviceID>{HIK_DEVICE_ID}</deviceID><dateTime>{iso}</dateTime><AccessControllerEvent>"
            f"<majorEventType>5</majorEventType><subEventType>1</subEventType><cardNo>{card}</cardNo>"
            f"<serialNo>{serial}</serialNo></AccessControllerEvent></EventNotificationAlert>"
        )
        return api.post("/hikvision/events", raw_body=xml.encode(), headers={"Content-Type": "application/xml"}, auth=False)
    payload = {"deviceID": HIK_DEVICE_ID, "dateTime": iso,
               "AccessControllerEvent": {"majorEventType": 5, "subEventType": 1, "cardNo": card, "serialNo": serial}}
    return api.post("/hikvision/events", payload, auth=False)


def pick_free_date(api: SaromApi, start: date) -> date:
    d = start
    for _ in range(60):
        if d.weekday() < 5:
            dash = api.get(f"/api/v1/dashboard/today?target_date={d}")
            pres = api.get(f"/api/v1/salas/presencas?school_date={d}&limit=1")
            if dash["entries_today"] == 0 and dash["exits_today"] == 0 and not pres:
                return d
        d -= timedelta(days=1)
    raise RuntimeError("Nenhum dia útil livre encontrado nos últimos 60 dias (use --date).")


def run(api: SaromApi, day: date, seed: int) -> int:
    students = api.get("/api/v1/students?search=SIM-")
    if len(students) < 100:
        print("Massa sintética não encontrada. Rode antes: python3 scripts/seed_and_validate.py seed")
        return 1
    plan = build_day_plan(students, seed)
    iso = lambda hhmmss: f"{day.isoformat()}T{hhmmss}{TZ}"  # noqa: E731
    serial_base = int(time.time()) % 100_000 * 1000
    serial = iter(range(serial_base, serial_base + 100_000))
    buf_dir = ROOT / "scripts" / ".sim_buffers"
    buf_dir.mkdir(exist_ok=True)
    for f in buf_dir.glob(".offline_buffer_*.json"):
        f.unlink()
    obs = Counter()
    t0 = time.time()
    print(f"\n=== Simulação de dia letivo CES Sarom — {day.strftime('%A %d/%m/%Y')} ===")
    print(f"Alunos sintéticos: {len(students)} | presentes: {len(plan.present)} | ausentes: {len(plan.absent)}")

    # 1) Portaria ao vivo (JSON + XML alternados) + toques repetidos < 45 s
    for i, (hh, s) in enumerate(sorted(plan.gate_live, key=lambda x: x[0])):
        send_gate_live(api, s["card_uid"], iso(hh), next(serial), as_xml=(i % 4 == 0))
        obs["gate_http_ok"] += 1
        if s in plan.gate_dup:
            send_gate_live(api, s["card_uid"], iso(_t(hh[:5], int(hh[6:]) + 20)), next(serial), as_xml=False)
    print(f"[1/5] Portaria: {obs['gate_http_ok']} leituras ao vivo via portaria-gateway "
          f"(+{len(plan.gate_dup)} toques repetidos; {len(plan.gate_offline)} retidas no buffer do Hikvision durante a queda)")

    # 2) Salas: ao vivo ou buffer offline em disco (3 salas em queda de 07:00 a 07:15)
    buffers: dict[str, _OfflineSalaBuffer] = {}
    for tap in plan.taps:
        ev = _build_classroom_event(tap.sala, tap.card, datetime.fromisoformat(iso(tap.hhmmss)))
        if tap.sala in OUTAGE_SALAS and in_outage(tap.hhmmss):
            buf = buffers.setdefault(tap.sala, _OfflineSalaBuffer(buf_dir / f".offline_buffer_{tap.sala}.json"))
            ev["is_offline_sync"] = True
            buf.append(ev)
            obs["sala_buffered"] += 1
            continue
        resp = _post_sala_readings(api, tap.sala, [ev])
        for r in resp["results"]:
            obs[f"sala_{r['result_status']}"] += 1
    print(f"[2/5] Salas: {len(plan.taps) - obs['sala_buffered']} leituras ao vivo | {obs['sala_buffered']} em buffer offline "
          f"({', '.join(f'{k}={len(b.load())}' for k, b in buffers.items())})")

    # 3) Leituras ao vivo das 11:50 chegam ANTES do lote offline da portaria
    provisional = Counter()
    for s in plan.recalc:
        r = send_gate_live(api, s["card_uid"], iso("11:50:00"), next(serial), as_xml=False)
        for item in r.get("backend_response", {}).get("results", []):
            provisional[item["event_type"]] += 1
    print(f"[3/5] Portaria: {len(plan.recalc)} saídas reais 11:50 recebidas antes do flush → classificação provisória {dict(provisional)}")

    # 4) Volta da internet: flush FORA DE ORDEM (salas embaralhadas, portaria em ordem reversa)
    rng = random.Random(seed)
    replay_copy: dict[str, list[dict]] = {}
    for sala, buf in buffers.items():
        items = buf.load()
        rng.shuffle(items)
        buf._save_unlocked(items)  # noqa: SLF001
        replay_copy[sala] = json.loads(json.dumps(items))
        _post_sala_readings(api, sala, items)
        buf.path.unlink(missing_ok=True)
    offline_batch = {"AcsEvent": {"responseStatusStrg": "OK", "numOfMatches": len(plan.gate_offline), "InfoList": [
        gate_json(s["card_uid"], iso(hh), next(serial), offline=True)
        for hh, s in sorted(plan.gate_offline, key=lambda x: x[0], reverse=True)]}}
    flush_resp = api.post("/hikvision/events", offline_batch, auth=False)
    print(f"[4/5] Rede restabelecida: buffers das salas descarregados embaralhados; lote Hikvision com "
          f"{len(plan.gate_offline)} eventos (ordem reversa) → recalculated_days="
          f"{flush_resp.get('backend_response', {}).get('recalculated_days')}")

    # 5) Replay idempotente (reenvio acidental dos mesmos lotes)
    replay_new = 0
    for sala, items in replay_copy.items():
        r = _post_sala_readings(api, sala, items)
        replay_new += r["registered"]
    gate_replay = api.post("/hikvision/events", offline_batch, auth=False).get("backend_response", {})
    replay_new += gate_replay.get("processed", 0)
    print(f"[5/5] Replay dos lotes offline: {replay_new} registros novos (esperado 0). Aguardando Celery/SIGA...")
    time.sleep(4)

    # ---------------- Auditoria: esperado vs. gravado no PostgreSQL ----------------
    dash = api.get(f"/api/v1/dashboard/today?target_date={day}")
    resumo = api.get(f"/api/v1/salas/resumo?target_date={day}")
    pres = api.get(f"/api/v1/salas/presencas?school_date={day}&limit=500")
    pst = Counter(p["status"] for p in pres)
    siga_logs = [lg for lg in api.get("/api/v1/siga/logs?limit=300") if lg["school_date"] == day.isoformat()]
    siga_status = Counter(lg["status"] for lg in siga_logs)
    unique_keys = len({lg["idempotency_key"] for lg in siga_logs})
    valid_rows = [p for p in pres if p["status"] in ("PRESENT", "LATE")]
    dup_pres = len(valid_rows) - len({(p["student_id"], p["grade_horaria_id"]) for p in valid_rows})

    recalc_ok = 0
    for s in plan.recalc:
        evs = api.get(f"/api/v1/reports/events?start_date={day}&end_date={day}&student_id={s['id']}")["items"]
        by_time = sorted(evs, key=lambda e: e["occurred_at"])
        if [e["event_type"] for e in by_time] == ["ENTRY", "EXIT"] and by_time[-1]["recalculated"]:
            recalc_ok += 1

    exp = plan.expected()
    got = {
        "portaria_entradas": dash["entries_today"],
        "portaria_saidas_recalculadas": recalc_ok,
        "portaria_duplicadas": dash["duplicates_today"],
        "dentro_da_escola_ao_final": dash["currently_inside_count"],
        "presencas_validas_aula": pst["PRESENT"] + pst["LATE"],
        "atrasos_late": pst["LATE"],
        "presentes_no_horario": pst["PRESENT"],
        "class_mismatch": pst["CLASS_MISMATCH"],
        "toques_repetidos_sala": obs["sala_already_registered"] + _count_flush_dups(plan),
        "alertas_portaria_x_sala": len(resumo["missing_in_classroom_alerts"]),
        "fila_siga": len(siga_logs),
    }
    print("\n" + "=" * 72)
    print(f"RELATÓRIO FINAL DE AUDITORIA — {day.strftime('%d/%m/%Y')}  ({time.time() - t0:.1f}s)")
    print("=" * 72)
    print(f"{'Métrica':<34}{'Esperado':>10}{'Gravado':>10}   Status")
    print("-" * 72)
    failures = 0
    for k, v in exp.items():
        ok = got[k] == v
        failures += 0 if ok else 1
        print(f"{k:<34}{v:>10}{got[k]:>10}   {'OK' if ok else 'DIVERGENTE'}")
    print("-" * 72)
    extra = [
        ("SIGA chaves de idempotência únicas", unique_keys == len(siga_logs)),
        ("Presenças duplicadas por aula = 0", dup_pres == 0),
        ("Replay offline sem novos registros", replay_new == 0),
    ]
    for label, ok in extra:
        failures += 0 if ok else 1
        print(f"{label:<54}   {'OK' if ok else 'FALHOU'}")
    print(f"Fila SIGA por status: {dict(siga_status)}  (SIGA_DRY_RUN=True)")
    print(f"Ausentes na portaria (faltas gerais): {len(plan.absent)}")
    alert_names = ", ".join(a["full_name"] for a in resumo["missing_in_classroom_alerts"][:5])
    print(f"Alertas Portaria×Sala: {alert_names}")
    print("=" * 72)
    print("RESULTADO:", "APROVADO ✅" if failures == 0 else f"{failures} DIVERGÊNCIA(S) ❌")
    return 0 if failures == 0 else 3


def _count_flush_dups(plan: DayPlan) -> int:
    """Toques repetidos cujo par ficou inteiro no buffer offline (deduplicados durante o flush)."""
    return sum(1 for t in plan.taps if t.kind == "dup_second" and t.sala in OUTAGE_SALAS and in_outage(t.hhmmss))


def main() -> int:
    p = argparse.ArgumentParser(description="Simulador de dia letivo completo — CES Sarom")
    p.add_argument("--base-url", default=None)
    p.add_argument("--date", default=None, help="AAAA-MM-DD (padrão: último dia útil sem dados)")
    p.add_argument("--seed", type=int, default=1435)
    args = p.parse_args()
    api = SaromApi(args.base_url) if args.base_url else SaromApi()
    api.login()
    day = date.fromisoformat(args.date) if args.date else pick_free_date(api, date.today())
    return run(api, day, args.seed)


if __name__ == "__main__":
    sys.exit(main())

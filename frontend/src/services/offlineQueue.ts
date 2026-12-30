import { getStoredToken } from '../lib/api';

const DB_NAME = 'ces_sarom_offline_db';
const DB_VERSION = 1;
const STORE_QUEUE = 'pending_readings';
const STORE_CACHE = 'offline_cache';

export interface OfflineReadingPayload {
  sala_id: string | number;
  card_uid: string;
  timestamp: string;
  event_id: string;
  is_offline_sync: boolean;
  active_turma?: string;
  override_disciplina?: string;
  override_id?: string;
  allow_other_classes?: boolean;
  repeat_slots?: number;
  local_aula?: string;
  substitute_teacher?: string;
}

export interface QueuedReadingItem {
  idempotency_key: string;
  timestamp_leitura: string;
  turma_efetiva: string;
  disciplina_efetiva: string;
  payload: OfflineReadingPayload;
  created_at: string;
}

function openDatabase(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, DB_VERSION);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains(STORE_QUEUE)) {
        db.createObjectStore(STORE_QUEUE, { keyPath: 'idempotency_key' });
      }
      if (!db.objectStoreNames.contains(STORE_CACHE)) {
        db.createObjectStore(STORE_CACHE, { keyPath: 'key' });
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

export function buildClassroomIdempotencyKey(params: {
  schoolDate: string;
  turmaEfetiva: string;
  disciplinaEfetiva: string;
  cardUid?: string;
  studentId?: number | string;
}): string {
  const ident = params.cardUid?.trim() || String(params.studentId ?? 'unknown');
  const normTurma = params.turmaEfetiva.trim().toLowerCase();
  const normDisc = params.disciplinaEfetiva.trim().toLowerCase();
  return `${params.schoolDate}|${normTurma}|${normDisc}|${ident}`;
}

export async function enqueueReading(item: QueuedReadingItem): Promise<number> {
  const db = await openDatabase();
  await new Promise<void>((resolve, reject) => {
    const tx = db.transaction(STORE_QUEUE, 'readwrite');
    tx.objectStore(STORE_QUEUE).put(item);
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
  db.close();
  return getPendingCount();
}

export async function getPendingReadings(): Promise<QueuedReadingItem[]> {
  const db = await openDatabase();
  const items = await new Promise<QueuedReadingItem[]>((resolve, reject) => {
    const tx = db.transaction(STORE_QUEUE, 'readonly');
    const req = tx.objectStore(STORE_QUEUE).getAll();
    req.onsuccess = () => resolve((req.result as QueuedReadingItem[]) || []);
    req.onerror = () => reject(req.error);
  });
  db.close();
  return items.sort((a, b) =>
    a.timestamp_leitura.localeCompare(b.timestamp_leitura)
  );
}

export async function getPendingCount(): Promise<number> {
  const db = await openDatabase();
  const count = await new Promise<number>((resolve, reject) => {
    const tx = db.transaction(STORE_QUEUE, 'readonly');
    const req = tx.objectStore(STORE_QUEUE).count();
    req.onsuccess = () => resolve(req.result || 0);
    req.onerror = () => reject(req.error);
  });
  db.close();
  return count;
}

export async function removePendingReading(idempotencyKey: string): Promise<void> {
  const db = await openDatabase();
  await new Promise<void>((resolve, reject) => {
    const tx = db.transaction(STORE_QUEUE, 'readwrite');
    tx.objectStore(STORE_QUEUE).delete(idempotencyKey);
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
  db.close();
}

export async function saveOfflineCache(key: string, data: unknown): Promise<void> {
  try {
    const db = await openDatabase();
    await new Promise<void>((resolve, reject) => {
      const tx = db.transaction(STORE_CACHE, 'readwrite');
      tx.objectStore(STORE_CACHE).put({
        key,
        data,
        updated_at: new Date().toISOString(),
      });
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error);
    });
    db.close();
  } catch {
    // ignore cache write errors
  }
}

export async function loadOfflineCache<T>(key: string): Promise<T | null> {
  try {
    const db = await openDatabase();
    const record = await new Promise<{ data: T } | undefined>((resolve, reject) => {
      const tx = db.transaction(STORE_CACHE, 'readonly');
      const req = tx.objectStore(STORE_CACHE).get(key);
      req.onsuccess = () => resolve(req.result as { data: T } | undefined);
      req.onerror = () => reject(req.error);
    });
    db.close();
    return record ? record.data : null;
  } catch {
    return null;
  }
}

const CLOCK_OFFSET_KEY = 'ces_sarom_clock_offset_ms';

/** Diferença (ms) entre o relógio do servidor e o relógio deste computador. */
export function getClockOffsetMs(): number {
  try {
    const raw = localStorage.getItem(CLOCK_OFFSET_KEY);
    const val = raw ? Number(raw) : 0;
    return Number.isFinite(val) ? val : 0;
  } catch {
    return 0;
  }
}

/** Horário oficial (servidor) estimado; funciona offline com o último ajuste conhecido. */
export function getServerNow(): Date {
  return new Date(Date.now() + getClockOffsetMs());
}

export function getClockSkewMinutes(): number {
  return Math.round(Math.abs(getClockOffsetMs()) / 60000);
}

export async function checkServerHealth(timeoutMs = 3000): Promise<boolean> {
  if (!navigator.onLine) return false;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const t0 = Date.now();
    const resp = await fetch('/api/v1/health', {
      method: 'GET',
      cache: 'no-store',
      signal: controller.signal,
    });
    if (resp.ok) {
      try {
        const body = (await resp.json()) as { timestamp_utc?: string };
        const serverMs = body.timestamp_utc ? Date.parse(body.timestamp_utc) : NaN;
        if (Number.isFinite(serverMs)) {
          const t1 = Date.now();
          const offset = serverMs + (t1 - t0) / 2 - t1;
          localStorage.setItem(CLOCK_OFFSET_KEY, String(Math.round(offset)));
        }
      } catch {
        // ignora falhas ao ler o horário do servidor
      }
    }
    return resp.ok;
  } catch {
    return false;
  } finally {
    clearTimeout(timer);
  }
}

export function playOfflineAlertBeep(): void {
  try {
    const AudioCtx =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext?: typeof AudioContext })
        .webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = 'triangle';
    osc.frequency.setValueAtTime(520, ctx.currentTime);
    osc.frequency.setValueAtTime(390, ctx.currentTime + 0.12);
    gain.gain.setValueAtTime(0.18, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.28);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + 0.3);
    setTimeout(() => {
      ctx.close().catch(() => {});
    }, 400);
  } catch {
    // AudioContext bloqueado ou indisponível
  }
}

export interface FlushResult {
  synced: number;
  remaining: number;
  authError: boolean;
}

export async function flushOfflineQueue(
  deviceCode = 'salas-usb-hid-hub'
): Promise<FlushResult> {
  const items = await getPendingReadings();
  if (items.length === 0) {
    return { synced: 0, remaining: 0, authError: false };
  }

  let synced = 0;
  let authError = false;
  const jwt = getStoredToken();

  for (const item of items) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 5000);
    try {
      const headers: Record<string, string> = {
        'Content-Type': 'application/json',
        'X-Device-Code': deviceCode,
        'X-Idempotency-Key': item.idempotency_key,
      };
      if (jwt) {
        headers['Authorization'] = `Bearer ${jwt}`;
      }
      const resp = await fetch('/api/v1/salas/leitura', {
        method: 'POST',
        headers,
        body: JSON.stringify({
          ...item.payload,
          is_offline_sync: true,
        }),
        signal: controller.signal,
      });

      if (resp.ok || resp.status === 409) {
        await removePendingReading(item.idempotency_key);
        synced += 1;
      } else if (resp.status === 401 || resp.status === 403) {
        authError = true;
        break;
      } else {
        // 5xx ou erro transitório: manter na fila e interromper o lote
        break;
      }
    } catch {
      // Erro de rede ou timeout: manter na fila
      break;
    } finally {
      clearTimeout(timer);
    }
  }

  const remaining = await getPendingCount();
  return { synced, remaining, authError };
}

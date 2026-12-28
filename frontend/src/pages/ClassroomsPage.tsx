import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  AlertCircle,
  ArrowUpRight,
  BookOpenCheck,
  CalendarDays,
  CheckCircle2,
  Clock,
  Download,
  FileSpreadsheet,
  FileText,
  LayoutGrid,
  MapPin,
  Plus,
  RefreshCw,
  RotateCw,
  Trash2,
  UserPlus,
  Users,
  X,
} from 'lucide-react';
import {
  apiRequest,
  downloadAuthenticatedFile,
  formatDateOnlyBR,
  formatDateTimeBR,
  formatTimeBR,
  getStoredUser,
} from '../lib/api';
import { ALL_STANDARD_CLASSES, SCHOOL_STAGES } from '../lib/schoolClasses';
import { CustomSelect, SelectOption } from '../components/CustomSelect';
import { StatusLegendBox } from '../components/StatusLegendBox';
import {
  buildClassroomIdempotencyKey,
  checkServerHealth,
  enqueueReading,
  flushOfflineQueue,
  getPendingCount,
  loadOfflineCache,
  playOfflineAlertBeep,
  saveOfflineCache,
} from '../services/offlineQueue';
import {
  ClassroomLiveAlertStudent,
  ClassroomSummary,
  GradeHorariaItem,
  PresencaAulaItem,
  PresencaAulaStatus,
  SalaItem,
  SigaSyncStatus,
  Student,
  SyncSigaLogItem,
  User,
} from '../types';

type DirecaoTabKey = 'turmas' | 'salas' | 'siga';
type ChamadaSubView = 'leituras' | 'nominal';
type GradeViewMode = 'calendario' | 'blocos';

const WEEKDAYS = [
  { value: 0, label: 'Segunda-feira', short: 'Seg' },
  { value: 1, label: 'Terça-feira', short: 'Ter' },
  { value: 2, label: 'Quarta-feira', short: 'Qua' },
  { value: 3, label: 'Quinta-feira', short: 'Qui' },
  { value: 4, label: 'Sexta-feira', short: 'Sex' },
  { value: 5, label: 'Sábado', short: 'Sáb' },
  { value: 6, label: 'Domingo', short: 'Dom' },
];

const CALENDAR_DAYS = WEEKDAYS.slice(0, 5); // Seg a Sex no calendário principal

const DEFAULT_MORNING_SLOTS = [
  { inicio: '07:00', fim: '07:50', label: '1º Horário' },
  { inicio: '07:50', fim: '08:40', label: '2º Horário' },
  { inicio: '08:40', fim: '09:30', label: '3º Horário' },
  { inicio: '09:45', fim: '10:35', label: '4º Horário' },
  { inicio: '10:35', fim: '11:25', label: '5º Horário' },
  { inicio: '11:25', fim: '12:15', label: '6º Horário' },
];

const DEFAULT_AFTERNOON_SLOTS = [
  { inicio: '13:00', fim: '13:50', label: '1º Horário (Tarde)' },
  { inicio: '13:50', fim: '14:40', label: '2º Horário (Tarde)' },
  { inicio: '14:40', fim: '15:30', label: '3º Horário (Tarde)' },
  { inicio: '15:50', fim: '16:40', label: '4º Horário (Tarde)' },
  { inicio: '16:40', fim: '17:30', label: '5º Horário (Tarde)' },
];

const STANDARD_DISCIPLINES = [
  'Língua Portuguesa',
  'Matemática',
  'Ciências',
  'História',
  'Geografia',
  'Física',
  'Química',
  'Biologia',
  'Inglês',
  'Educação Física',
  'Artes',
  'Informática',
  'Projetos / GoMaker',
  'Redação',
  'Filosofia',
  'Sociologia',
  'Linguagem Oral',
  'Psicomotricidade',
  'Música',
  'Aula Vaga / Substituição',
];

const SPECIAL_SHARED_ROOMS = [
  {
    codigo: 'gomaker',
    nome: 'GoMaker (Sala de Reuniões e Atividades Extraclasse)',
    filterLabel: 'GoMaker (Reuniões e Extraclasse)',
    keywords: ['gomaker', 'go maker', 'reuni', 'extraclasse'],
  },
  {
    codigo: 'sala-informatica',
    nome: 'Sala de Informática',
    filterLabel: 'Sala de Informática',
    keywords: ['informatica', 'informática'],
  },
  {
    codigo: 'sala-artes',
    nome: 'Sala de Artes',
    filterLabel: 'Sala de Artes',
    keywords: ['artes'],
  },
] as const;

function matchesSpecialRoomFilter(
  filterCode: string,
  salaCodigo?: string | null,
  salaNome?: string | null
): boolean {
  if (!filterCode) return true;
  const spec = SPECIAL_SHARED_ROOMS.find((r) => r.codigo === filterCode);
  if (!spec) return true;
  const codeNorm = (salaCodigo || '').trim().toLowerCase();
  const nameNorm = (salaNome || '').trim().toLowerCase();
  if (codeNorm === spec.codigo) return true;
  return spec.keywords.some((kw) => codeNorm.includes(kw) || nameNorm.includes(kw));
}

const STATUS_BADGE: Record<PresencaAulaStatus, { label: string; cls: string }> = {
  PRESENT: {
    label: 'Presente',
    cls: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  },
  LATE: {
    label: 'Atraso tolerado',
    cls: 'bg-amber-50 text-amber-800 border-amber-200',
  },
  UNSCHEDULED_SLOT: {
    label: 'Fora da grade',
    cls: 'bg-slate-100 text-slate-600 border-slate-200',
  },
  CLASS_MISMATCH: {
    label: 'Turma divergente',
    cls: 'bg-orange-50 text-orange-800 border-orange-200',
  },
  UNKNOWN_CARD: {
    label: 'Cartão novo',
    cls: 'bg-rose-50 text-rose-700 border-rose-200',
  },
  IGNORED_INACTIVE: {
    label: 'Aluno inativo',
    cls: 'bg-slate-100 text-slate-400 border-slate-200',
  },
};

const SIGA_BADGE: Record<SigaSyncStatus, { label: string; cls: string }> = {
  SUCCESS: {
    label: 'SIGA OK',
    cls: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  },
  DRY_RUN: {
    label: 'SIGA Simulado',
    cls: 'bg-sky-50 text-sky-800 border-sky-200',
  },
  PENDING: {
    label: 'Na fila',
    cls: 'bg-slate-100 text-slate-600 border-slate-200',
  },
  RETRYING: {
    label: 'Retentando',
    cls: 'bg-amber-50 text-amber-800 border-amber-200',
  },
  FAILED: {
    label: 'Falha SIGA',
    cls: 'bg-rose-50 text-rose-700 border-rose-200',
  },
  SKIPPED: {
    label: 'Não aplicável',
    cls: 'bg-slate-50 text-slate-400 border-slate-200/70',
  },
};

function getDisciplinePalette(disciplina: string): {
  bg: string;
  border: string;
  title: string;
  pill: string;
} {
  const norm = disciplina.toLowerCase();
  if (norm.includes('matem') || norm.includes('físic')) {
    return {
      bg: 'bg-sky-50/90 hover:bg-sky-50',
      border: 'border-sky-200 border-l-4 border-l-sky-600',
      title: 'text-sky-950',
      pill: 'bg-sky-100 text-sky-800',
    };
  }
  if (norm.includes('portug') || norm.includes('reda') || norm.includes('linguag')) {
    return {
      bg: 'bg-emerald-50/90 hover:bg-emerald-50',
      border: 'border-emerald-200 border-l-4 border-l-emerald-600',
      title: 'text-emerald-950',
      pill: 'bg-emerald-100 text-emerald-800',
    };
  }
  if (norm.includes('hist') || norm.includes('filos') || norm.includes('sociol')) {
    return {
      bg: 'bg-amber-50/90 hover:bg-amber-50',
      border: 'border-amber-200 border-l-4 border-l-amber-500',
      title: 'text-amber-950',
      pill: 'bg-amber-100 text-amber-800',
    };
  }
  if (norm.includes('ciênc') || norm.includes('biolog') || norm.includes('quím')) {
    return {
      bg: 'bg-teal-50/90 hover:bg-teal-50',
      border: 'border-teal-200 border-l-4 border-l-teal-600',
      title: 'text-teal-950',
      pill: 'bg-teal-100 text-teal-800',
    };
  }
  if (norm.includes('geograf') || norm.includes('ingl')) {
    return {
      bg: 'bg-indigo-50/90 hover:bg-indigo-50',
      border: 'border-indigo-200 border-l-4 border-l-indigo-600',
      title: 'text-indigo-950',
      pill: 'bg-indigo-100 text-indigo-800',
    };
  }
  return {
    bg: 'bg-violet-50/80 hover:bg-violet-50',
    border: 'border-violet-200 border-l-4 border-l-violet-500',
    title: 'text-violet-950',
    pill: 'bg-violet-100 text-violet-800',
  };
}

export function ClassroomsPage({
  mode = 'chamada',
}: {
  mode?: 'chamada' | 'grade' | 'direcao';
}) {
  const navigate = useNavigate();
  const currentUser = getStoredUser<User>();
  const isSalaRole = currentUser?.role === 'sala';

  const [summary, setSummary] = useState<ClassroomSummary | null>(null);
  const [salas, setSalas] = useState<SalaItem[]>([]);
  const [allGrades, setAllGrades] = useState<GradeHorariaItem[]>([]);
  const [presencas, setPresencas] = useState<PresencaAulaItem[]>([]);
  const [students, setStudents] = useState<Student[]>([]);
  const [sigaLogs, setSigaLogs] = useState<SyncSigaLogItem[]>([]);
  const [toast, setToast] = useState<string | null>(null);

  // Estado persistente da turma ativa
  const [activeTurma, setActiveTurma] = useState<string>(() => {
    try {
      return localStorage.getItem('ces_sarom_active_turma') || '6º Ano EF';
    } catch {
      return '6º Ano EF';
    }
  });
  const [overrideDisciplina, setOverrideDisciplina] = useState<string>('');
  const [allowOtherClasses, setAllowOtherClasses] = useState<boolean>(false);
  const [chamadaSubView, setChamadaSubView] = useState<ChamadaSubView>('leituras');
  const [chamadaSpecialRoomFilter, setChamadaSpecialRoomFilter] = useState<string>('');

  // Estado da resiliência offline (IndexedDB + Service Worker + Alerta híbrido)
  const [isOnline, setIsOnline] = useState<boolean>(() => navigator.onLine);
  const [pendingCount, setPendingCount] = useState<number>(0);
  const [syncState, setSyncState] = useState<'idle' | 'syncing' | 'done' | 'auth_error'>('idle');
  const [cardInput, setCardInput] = useState<string>('');
  const [scanningCard, setScanningCard] = useState<boolean>(false);
  const usbInputRef = useRef<HTMLInputElement>(null);
  const hadOfflineFailureRef = useRef<boolean>(false);

  // Estado da tela Grade Horária (/salas/grade)
  const [gradeViewMode, setGradeViewMode] = useState<GradeViewMode>('calendario');
  const [gradeTurma, setGradeTurma] = useState<string>(() => {
    try {
      return localStorage.getItem('ces_sarom_active_turma') || '6º Ano EF';
    } catch {
      return '6º Ano EF';
    }
  });
  const [gradeSalaFilter, setGradeSalaFilter] = useState<string>('');

  // Estado da tela Controle da Direção (/salas/direcao)
  const [direcaoTab, setDirecaoTab] = useState<DirecaoTabKey>('turmas');
  const [direcaoDate, setDirecaoDate] = useState<string>(() =>
    new Date().toISOString().slice(0, 10)
  );
  const [direcaoTurma, setDirecaoTurma] = useState<string>('');
  const [sigaStatusFilter, setSigaStatusFilter] = useState<string>('');
  const [retryingLogId, setRetryingLogId] = useState<number | null>(null);
  const [batchRetrying, setBatchRetrying] = useState<boolean>(false);
  const [downloadingReport, setDownloadingReport] = useState<string | null>(null);

  // Modal Nova Aula na Grade
  const [showGradeModal, setShowGradeModal] = useState(false);
  const [grSalaId, setGrSalaId] = useState<string>('');
  const [grTurma, setGrTurma] = useState<string>('6º Ano EF');
  const [grDisc, setGrDisc] = useState<string>('Matemática');
  const [grProf, setGrProf] = useState<string>('');
  const [grDia, setGrDia] = useState<number>(0);
  const [grInicio, setGrInicio] = useState<string>('07:00');
  const [grFim, setGrFim] = useState<string>('07:50');
  const [grSigaId, setGrSigaId] = useState<string>('');

  // Modal Nova Sala
  const [showSalaModal, setShowSalaModal] = useState(false);
  const [sCodigo, setSCodigo] = useState('sala-15');
  const [sNome, setSNome] = useState('');
  const [sTurma, setSTurma] = useState('6º Ano EF');

  // Modal Presença Manual em Sala (aluno sem cartão)
  const [showManualModal, setShowManualModal] = useState(false);
  const [manualStudentId, setManualStudentId] = useState<string>('');
  const [manualObs, setManualObs] = useState<string>('Aluno sem cartão RFID na sala');

  const notify = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast((c) => (c === msg ? null : c)), 4500);
  };

  const handleSelectActiveTurma = (turma: string) => {
    setActiveTurma(turma);
    setGradeTurma(turma);
    setOverrideDisciplina('');
    try {
      localStorage.setItem('ces_sarom_active_turma', turma);
    } catch {
      // ignore storage errors
    }
  };

  const turmaOptions: SelectOption[] = useMemo(
    () =>
      SCHOOL_STAGES.flatMap((stage) =>
        stage.classes.map((cls) => ({
          value: cls,
          label: cls,
          group: stage.label,
        }))
      ),
    []
  );

  const loadAll = useCallback(async () => {
    try {
      const [sumData, salasData, presData, gradesData, logsData, studentsData] =
        await Promise.all([
          apiRequest<ClassroomSummary>('/api/v1/salas/resumo'),
          apiRequest<SalaItem[]>('/api/v1/salas'),
          apiRequest<PresencaAulaItem[]>('/api/v1/salas/presencas?limit=500'),
          apiRequest<GradeHorariaItem[]>('/api/v1/salas/grades'),
          isSalaRole
            ? Promise.resolve([] as SyncSigaLogItem[])
            : apiRequest<SyncSigaLogItem[]>('/api/v1/siga/logs?limit=150'),
          apiRequest<Student[]>('/api/v1/students?is_active=true'),
        ]);

      setSummary(sumData);
      setSalas(salasData);
      setPresencas(presData);
      setAllGrades(gradesData);
      setSigaLogs(logsData);
      setStudents(studentsData);
      setIsOnline(true);
      if (salasData.length > 0 && !grSalaId) {
        setGrSalaId(String(salasData[0].id));
      }

      // Cache local para operação integralmente offline em /salas
      saveOfflineCache('summary', sumData);
      saveOfflineCache('salas', salasData);
      saveOfflineCache('grades', gradesData);
      saveOfflineCache('students', studentsData);
    } catch (err) {
      console.warn('Falha ao carregar dados do servidor, usando cache local:', err);
      const [cSum, cSalas, cGrades, cStudents] = await Promise.all([
        loadOfflineCache<ClassroomSummary>('summary'),
        loadOfflineCache<SalaItem[]>('salas'),
        loadOfflineCache<GradeHorariaItem[]>('grades'),
        loadOfflineCache<Student[]>('students'),
      ]);
      if (cSum) setSummary(cSum);
      if (cSalas) setSalas(cSalas);
      if (cGrades) setAllGrades(cGrades);
      if (cStudents) setStudents(cStudents);
    }
  }, [grSalaId, isSalaRole]);

  useEffect(() => {
    loadAll();
    const t = setInterval(loadAll, 7000);
    return () => clearInterval(t);
  }, [loadAll]);

  // Monitoramento de rede (online/offline + ping /api/v1/health) e flush automático
  const runAutoFlush = useCallback(async () => {
    const cnt = await getPendingCount();
    setPendingCount(cnt);
    if (cnt === 0) return;

    const healthy = await checkServerHealth(3000);
    setIsOnline(healthy);
    if (!healthy) return;

    setSyncState('syncing');
    const res = await flushOfflineQueue();
    setPendingCount(res.remaining);
    if (res.authError) {
      setSyncState('auth_error');
    } else if (res.remaining === 0 && res.synced > 0) {
      hadOfflineFailureRef.current = false;
      setSyncState('done');
      await loadAll();
      setTimeout(() => {
        setSyncState((cur) => (cur === 'done' ? 'idle' : cur));
      }, 5000);
    } else {
      setSyncState('idle');
    }
  }, [loadAll]);

  useEffect(() => {
    getPendingCount().then(setPendingCount).catch(() => {});

    const handleOnline = () => {
      checkServerHealth(3000).then((ok) => {
        setIsOnline(ok);
        if (ok) runAutoFlush();
      });
    };
    const handleOffline = () => {
      setIsOnline(false);
    };

    window.addEventListener('online', handleOnline);
    window.addEventListener('offline', handleOffline);

    const healthTimer = setInterval(async () => {
      const ok = await checkServerHealth(3000);
      setIsOnline(ok);
      if (ok) {
        const cnt = await getPendingCount();
        setPendingCount(cnt);
        if (cnt > 0) {
          runAutoFlush();
        }
      }
    }, 10000);

    return () => {
      window.removeEventListener('online', handleOnline);
      window.removeEventListener('offline', handleOffline);
      clearInterval(healthTimer);
    };
  }, [runAutoFlush]);

  // Bloqueio de fechamento acidental enquanto houver leituras pendentes na fila
  useEffect(() => {
    if (pendingCount === 0) return;
    const handleBeforeUnload = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = '';
    };
    window.addEventListener('beforeunload', handleBeforeUnload);
    return () => window.removeEventListener('beforeunload', handleBeforeUnload);
  }, [pendingCount]);

  // Utilitários de data/hora atual
  const now = new Date();
  const hhmm = `${String(now.getHours()).padStart(2, '0')}:${String(
    now.getMinutes()
  ).padStart(2, '0')}`;
  const todayWeekday = now.getDay() === 0 ? 6 : now.getDay() - 1;

  // Dados derivados exclusivos da Turma Ativa (para /salas)
  const turmaGradesToday = useMemo(
    () =>
      allGrades
        .filter((g) => g.turma === activeTurma && g.dia_semana === todayWeekday && g.is_active)
        .sort((a, b) => a.hora_inicio.localeCompare(b.hora_inicio)),
    [allGrades, activeTurma, todayWeekday]
  );

  const currentSlot = useMemo(
    () =>
      turmaGradesToday.find(
        (g) => g.hora_inicio.slice(0, 5) <= hhmm && hhmm <= g.hora_fim.slice(0, 5)
      ) || null,
    [turmaGradesToday, hhmm]
  );

  const activeSalaForTurma = useMemo(
    () =>
      salas.find((s) => s.id === currentSlot?.sala_id) ||
      salas.find((s) => s.turma_padrao === activeTurma) ||
      salas[0] ||
      null,
    [salas, currentSlot, activeTurma]
  );

  const effectiveDisciplina =
    overrideDisciplina.trim() || currentSlot?.disciplina || 'Sem aula na grade';

  const turmaStudents = useMemo(
    () =>
      students
        .filter((s) => s.grade_class === activeTurma && s.is_active)
        .sort((a, b) => a.full_name.localeCompare(b.full_name, 'pt-BR')),
    [students, activeTurma]
  );

  const turmaPresencas = useMemo(
    () =>
      presencas.filter((p) => {
        const belongsToTurma =
          p.student_grade_class === activeTurma || p.turma_aula === activeTurma;
        if (!belongsToTurma) return false;
        return matchesSpecialRoomFilter(
          chamadaSpecialRoomFilter,
          p.sala_codigo,
          p.sala_nome
        );
      }),
    [presencas, activeTurma, chamadaSpecialRoomFilter]
  );

  const turmaValidStudentIds = useMemo(() => {
    const ids = new Set<number>();
    for (const p of turmaPresencas) {
      if (p.student_id && (p.status === 'PRESENT' || p.status === 'LATE')) {
        ids.add(p.student_id);
      }
    }
    return ids;
  }, [turmaPresencas]);

  const turmaLateCount = useMemo(
    () => turmaPresencas.filter((p) => p.status === 'LATE').length,
    [turmaPresencas]
  );

  const turmaAlerts = useMemo(
    () =>
      (summary?.missing_in_classroom_alerts ?? []).filter(
        (al) => al.grade_class === activeTurma
      ),
    [summary, activeTurma]
  );

  const allDisciplineOptions: SelectOption[] = useMemo(() => {
    const set = new Set<string>([
      ...allGrades.map((g) => g.disciplina),
      ...STANDARD_DISCIPLINES,
    ]);
    return Array.from(set)
      .filter(Boolean)
      .sort((a, b) => a.localeCompare(b, 'pt-BR'))
      .map((d) => ({ value: d, label: d }));
  }, [allGrades]);

  // Ações
  const handleCardScanSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const rawUid = cardInput.trim();
    if (!rawUid || scanningCard) return;

    setScanningCard(true);
    setCardInput('');
    const nowIso = new Date().toISOString();
    const schoolDate = summary?.school_date || nowIso.slice(0, 10);
    const salaTarget = activeSalaForTurma?.codigo || 'sala-01';
    const idemKey = buildClassroomIdempotencyKey({
      schoolDate,
      turmaEfetiva: activeTurma,
      disciplinaEfetiva: effectiveDisciplina,
      cardUid: rawUid,
    });
    const payload = {
      sala_id: salaTarget,
      card_uid: rawUid,
      timestamp: nowIso,
      event_id: `web-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
      is_offline_sync: false,
      active_turma: activeTurma,
      override_disciplina: overrideDisciplina.trim() || undefined,
      allow_other_classes: allowOtherClasses,
    };

    const queueOffline = async () => {
      const count = await enqueueReading({
        idempotency_key: idemKey,
        timestamp_leitura: nowIso,
        turma_efetiva: activeTurma,
        disciplina_efetiva: effectiveDisciplina,
        payload,
        created_at: nowIso,
      });
      setPendingCount(count);
      setIsOnline(false);
      if (!hadOfflineFailureRef.current) {
        hadOfflineFailureRef.current = true;
        playOfflineAlertBeep();
      }
      notify('Sem internet — chamada salva neste computador');
    };

    try {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 4000);
      const resp = await fetch('/api/v1/salas/leitura', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-Device-Token': 'ces-device-token-salas-usb-01',
          'X-Device-Code': 'salas-usb-hid-hub',
          'X-Idempotency-Key': idemKey,
        },
        body: JSON.stringify(payload),
        signal: controller.signal,
      });
      clearTimeout(timer);

      if (!resp.ok) {
        if (resp.status >= 500) {
          await queueOffline();
        } else {
          const errData = await resp.json().catch(() => ({}));
          notify(errData?.detail || `Erro HTTP ${resp.status}`);
        }
      } else {
        const data = await resp.json();
        const item = data?.results?.[0];
        if (item?.attendance_status === 'CLASS_MISMATCH') {
          notify(item.detail || 'Aluno pertence a outra turma.');
        } else if (item?.student_name) {
          notify(`Presença registrada: ${item.student_name}`);
        } else {
          notify('Leitura processada.');
        }
        await loadAll();
      }
    } catch {
      await queueOffline();
    } finally {
      setScanningCard(false);
      setTimeout(() => usbInputRef.current?.focus(), 20);
    }
  };

  const handleSeed14Salas = async () => {
    await apiRequest('/api/v1/salas/seed-14?include_sample_schedules=true', {
      method: 'POST',
    });
    notify('14 salas padrão e grade horária inicial criadas com sucesso.');
    await loadAll();
  };

  const openNewGradeModal = (opts?: {
    turma?: string;
    dia?: number;
    inicio?: string;
    fim?: string;
  }) => {
    const targetTurma = opts?.turma || (mode === 'grade' ? gradeTurma : activeTurma);
    setGrTurma(targetTurma);
    const matchingSala =
      salas.find((s) => s.turma_padrao === targetTurma) || salas[0];
    if (matchingSala) setGrSalaId(String(matchingSala.id));
    setGrDia(opts?.dia ?? (todayWeekday <= 4 ? todayWeekday : 0));
    setGrInicio(opts?.inicio || '07:00');
    setGrFim(opts?.fim || '07:50');
    setShowGradeModal(true);
  };

  const specialRoomFilterOptions: SelectOption[] = useMemo(
    () => [
      { value: '', label: 'Todos os espaços (Sala da turma + Especiais)' },
      ...SPECIAL_SHARED_ROOMS.map((r) => ({
        value: r.codigo,
        label: r.filterLabel,
      })),
    ],
    []
  );

  const modalSalaOptions: SelectOption[] = useMemo(() => {
    const specialOpts: SelectOption[] = SPECIAL_SHARED_ROOMS.map((spec) => {
      const existing = salas.find((s) =>
        matchesSpecialRoomFilter(spec.codigo, s.codigo, s.nome)
      );
      return {
        value: existing ? String(existing.id) : `special:${spec.codigo}`,
        label: spec.nome,
        group: 'Salas Especiais Compartilhadas',
      };
    });

    const regularOpts: SelectOption[] = salas
      .filter(
        (s) =>
          !SPECIAL_SHARED_ROOMS.some((spec) =>
            matchesSpecialRoomFilter(spec.codigo, s.codigo, s.nome)
          )
      )
      .map((s) => ({
        value: String(s.id),
        label: s.nome,
        group: 'Salas Regulares das Turmas',
      }));

    return [...specialOpts, ...regularOpts];
  }, [salas]);

  const handleCreateGrade = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      let resolvedSalaId = Number(grSalaId);
      if (grSalaId.startsWith('special:')) {
        const specCode = grSalaId.replace('special:', '');
        const specDef = SPECIAL_SHARED_ROOMS.find((r) => r.codigo === specCode);
        if (specDef) {
          const createdSala = await apiRequest<SalaItem>('/api/v1/salas', {
            method: 'POST',
            body: JSON.stringify({
              codigo: specDef.codigo,
              nome: specDef.nome,
              turma_padrao: null,
            }),
          });
          resolvedSalaId = createdSala.id;
        }
      }

      await apiRequest('/api/v1/salas/grades', {
        method: 'POST',
        body: JSON.stringify({
          sala_id: resolvedSalaId,
          turma: grTurma,
          disciplina: grDisc,
          professor_nome: grProf || null,
          dia_semana: grDia,
          hora_inicio: grInicio,
          hora_fim: grFim,
          siga_diario_id: grSigaId || null,
        }),
      });
      setShowGradeModal(false);
      setGrSigaId('');
      notify(`Aula de ${grDisc} adicionada ao ${grTurma}.`);
      await loadAll();
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Erro ao criar horário.');
    }
  };

  const handleDeleteGrade = async (gradeId: number) => {
    await apiRequest(`/api/v1/salas/grades/${gradeId}`, { method: 'DELETE' });
    notify('Horário removido da grade.');
    await loadAll();
  };

  const handleCreateSala = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await apiRequest('/api/v1/salas', {
        method: 'POST',
        body: JSON.stringify({
          codigo: sCodigo,
          nome: sNome,
          turma_padrao: sTurma || null,
        }),
      });
      setShowSalaModal(false);
      setSNome('');
      notify('Sala cadastrada com sucesso.');
      await loadAll();
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Erro ao cadastrar sala.');
    }
  };

  const handleQuickManualPresence = async (
    studentId: number,
    studentTurma: string,
    obsText = 'Presença confirmada manualmente pela coordenação/professor'
  ) => {
    const targetGrade =
      allGrades.find(
        (g) => g.turma === studentTurma && g.dia_semana === todayWeekday && g.is_active
      ) ||
      allGrades.find((g) => g.turma === studentTurma && g.is_active) ||
      allGrades[0];

    if (!targetGrade) {
      notify('Cadastre ao menos um horário na Grade Horária antes de lançar presença manual.');
      return;
    }

    const salaId =
      targetGrade.sala_id ||
      salas.find((s) => s.turma_padrao === studentTurma)?.id ||
      salas[0]?.id;

    if (!salaId) {
      notify('Nenhuma sala ativa encontrada.');
      return;
    }

    try {
      await apiRequest('/api/v1/salas/presencas/manual', {
        method: 'POST',
        body: JSON.stringify({
          sala_id: salaId,
          grade_horaria_id: targetGrade.id,
          student_id: studentId,
          observacao: obsText,
        }),
      });
      notify('Presença registrada em sala e enviada para a fila do SIGA.');
      setShowManualModal(false);
      await loadAll();
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Falha ao lançar presença manual.');
    }
  };

  const handleSubmitManualModal = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!manualStudentId) return;
    await handleQuickManualPresence(Number(manualStudentId), activeTurma, manualObs);
  };

  const handleRetrySiga = async (logId: number) => {
    setRetryingLogId(logId);
    try {
      const updated = await apiRequest<SyncSigaLogItem>(
        `/api/v1/siga/logs/${logId}/retry`,
        { method: 'POST' }
      );
      notify(`Reprocessado: status ${updated.status}`);
      await loadAll();
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Falha ao reprocessar SIGA.');
    } finally {
      setRetryingLogId(null);
    }
  };

  const handleBatchRetrySiga = async () => {
    setBatchRetrying(true);
    try {
      const params = new URLSearchParams();
      if (direcaoDate) params.set('target_date', direcaoDate);
      if (direcaoTurma) params.set('turma', direcaoTurma);
      const qs = params.toString() ? `?${params.toString()}` : '';
      const res = await apiRequest<{ requeued: number }>(
        `/api/v1/siga/requeue-failed${qs}`,
        { method: 'POST' }
      );
      notify(
        res.requeued > 0
          ? `${res.requeued} presença(s) reenfileirada(s) para envio ao SIGA.`
          : 'Não há presenças com falha para o filtro selecionado.'
      );
      await loadAll();
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Erro ao reprocessar fila SIGA.');
    } finally {
      setBatchRetrying(false);
    }
  };

  const classBreakdown = useMemo(() => {
    const alertsByClass = new Map<string, ClassroomLiveAlertStudent[]>();
    for (const al of summary?.missing_in_classroom_alerts ?? []) {
      const list = alertsByClass.get(al.grade_class) || [];
      list.push(al);
      alertsByClass.set(al.grade_class, list);
    }

    return ALL_STANDARD_CLASSES.map((turma) => {
      const enrolled = students.filter((s) => s.grade_class === turma && s.is_active);
      const validIds = new Set<number>();
      let late = 0;
      for (const p of presencas) {
        if (p.student_grade_class === turma || p.turma_aula === turma) {
          if (p.student_id && (p.status === 'PRESENT' || p.status === 'LATE')) {
            validIds.add(p.student_id);
          }
          if (p.status === 'LATE') late += 1;
        }
      }
      const missingInRoom = alertsByClass.get(turma) || [];
      const rate =
        enrolled.length > 0 ? Math.round((validIds.size / enrolled.length) * 100) : 0;
      const defaultSala = salas.find((s) => s.turma_padrao === turma);
      return {
        turma,
        enrolledCount: enrolled.length,
        presentCount: validIds.size,
        lateCount: late,
        missingInRoom,
        rate,
        salaNome: defaultSala?.nome || 'Multiturma',
      };
    });
  }, [students, presencas, summary, salas]);

  const handleDownloadServerReport = async (
    key: string,
    url: string,
    fallback: string
  ) => {
    setDownloadingReport(key);
    try {
      await downloadAuthenticatedFile(url, fallback);
      notify('Relatório gerado com sucesso.');
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Erro ao baixar relatório.');
    } finally {
      setDownloadingReport(null);
    }
  };

  // ============================================================================
  // CÁLCULO DA MATRIZ DO CALENDÁRIO SEMANAL (/salas/grade)
  // ============================================================================
  const calendarData = useMemo(() => {
    const filtered = allGrades.filter((g) => {
      if (g.turma !== gradeTurma) return false;
      if (
        gradeSalaFilter &&
        !matchesSpecialRoomFilter(gradeSalaFilter, g.sala_codigo, g.sala_nome)
      ) {
        return false;
      }
      return true;
    });

    const slotMap = new Map<string, { inicio: string; fim: string }>();
    for (const g of filtered) {
      const ini = g.hora_inicio.slice(0, 5);
      const fim = g.hora_fim.slice(0, 5);
      slotMap.set(`${ini}-${fim}`, { inicio: ini, fim });
    }

    // Se a turma ainda não tiver horários, exibe grade base sugerida do turno correspondente
    if (slotMap.size === 0) {
      const isAfternoon =
        gradeTurma.includes('Maternal') ||
        gradeTurma.includes('Período') && filtered.length === 0 && false;
      const defaults = isAfternoon ? DEFAULT_AFTERNOON_SLOTS : DEFAULT_MORNING_SLOTS;
      for (const s of defaults) {
        slotMap.set(`${s.inicio}-${s.fim}`, { inicio: s.inicio, fim: s.fim });
      }
    }

    const slots = Array.from(slotMap.values()).sort((a, b) =>
      a.inicio.localeCompare(b.inicio)
    );

    const cellLookup = new Map<string, GradeHorariaItem[]>();
    for (const g of filtered) {
      const key = `${g.dia_semana}|${g.hora_inicio.slice(0, 5)}-${g.hora_fim.slice(0, 5)}`;
      const arr = cellLookup.get(key) || [];
      arr.push(g);
      cellLookup.set(key, arr);
    }

    return { slots, cellLookup, totalClasses: filtered.length };
  }, [allGrades, gradeTurma, gradeSalaFilter]);

  return (
    <div className="space-y-6">
      {/* Faixa Fixa Persistente de Status Offline / Sincronização (sem roubar foco) */}
      {(syncState === 'done' ||
        syncState === 'syncing' ||
        syncState === 'auth_error' ||
        !isOnline ||
        pendingCount > 0) && (
        <div
          role="status"
          aria-live="polite"
          className={`rounded-xl border px-4 py-3 text-xs font-semibold flex items-center justify-between gap-3 ${
            syncState === 'done'
              ? 'bg-emerald-50 border-emerald-300 text-emerald-900'
              : syncState === 'syncing'
              ? 'bg-sky-50 border-sky-300 text-sky-900'
              : syncState === 'auth_error'
              ? 'bg-rose-50 border-rose-300 text-rose-900'
              : 'bg-amber-50 border-amber-300 text-amber-950'
          }`}
        >
          <span>
            {syncState === 'done'
              ? 'Todas as chamadas pendentes foram computadas no sistema.'
              : syncState === 'syncing'
              ? `Conexão restabelecida — sincronizando ${pendingCount} chamadas pendentes...`
              : syncState === 'auth_error'
              ? `Sessão expirada — faça login novamente para sincronizar ${pendingCount} chamadas pendentes.`
              : `Computador sem acesso à internet — chamadas não computadas no servidor (${pendingCount} pendentes). Reenvio automático ao voltar.`}
          </span>
          {pendingCount > 0 && isOnline && syncState !== 'syncing' && (
            <button
              type="button"
              onClick={runAutoFlush}
              className="rounded-lg bg-white border border-slate-300 px-3 py-1 text-xs font-bold text-slate-800 hover:bg-slate-50 shrink-0"
            >
              Sincronizar agora
            </button>
          )}
        </div>
      )}

      {toast && (
        <div className="fixed bottom-5 right-5 z-50 rounded-xl bg-slate-900 text-white px-4 py-3 text-xs font-medium shadow-xl flex items-center gap-3 pointer-events-auto">
          <span>{toast}</span>
          <button
            type="button"
            tabIndex={-1}
            onClick={() => setToast(null)}
            className="text-slate-400 hover:text-white"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* ========================================================================
          VISÃO 1: CHAMADA DA TURMA (/salas) — 100% ISOLADA NA TURMA SELECIONADA
      ======================================================================== */}
      {mode === 'chamada' && (
        <>
          {/* Cabeçalho da Turma Ativa */}
          <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <span className="inline-flex items-center rounded-md bg-emerald-700 px-2.5 py-1 text-xs font-bold text-white">
                  Turma ativa: {activeTurma}
                </span>
                {activeSalaForTurma && (
                  <span className="inline-flex items-center rounded-md bg-white border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-600">
                    {activeSalaForTurma.nome}
                  </span>
                )}
                <span className="text-xs text-slate-500">
                  {summary ? formatDateOnlyBR(summary.school_date) : 'Hoje'}
                </span>
              </div>
              <h1 className="text-2xl font-bold tracking-tight text-slate-900 mt-2">
                Frequência da Turma — {activeTurma}
              </h1>
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
              {!isSalaRole && (
                <button
                  type="button"
                  disabled={downloadingReport === 'turma-xlsx'}
                  onClick={() =>
                    handleDownloadServerReport(
                      'turma-xlsx',
                      `/api/v1/salas/export-chamada.xlsx?turma=${encodeURIComponent(
                        activeTurma
                      )}${
                        summary?.school_date
                          ? `&target_date=${summary.school_date}`
                          : ''
                      }`,
                      `chamada_${activeTurma}.xlsx`
                    )
                  }
                  className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-bold text-slate-800 hover:border-[#14532D] hover:text-[#14532D] shadow-2xs disabled:opacity-50 transition-colors"
                >
                  <FileSpreadsheet className="h-4 w-4 text-[#14532D]" />
                  Planilha da Turma (.xlsx)
                </button>
              )}
              <button
                onClick={() => {
                  if (turmaStudents.length > 0 && !manualStudentId) {
                    setManualStudentId(String(turmaStudents[0].id));
                  }
                  setShowManualModal(true);
                }}
                className="inline-flex items-center gap-2 rounded-lg bg-[#14532D] px-4 py-2 text-xs font-bold text-white hover:bg-emerald-900 shadow-2xs transition-colors"
              >
                <UserPlus className="h-4 w-4" />
                Presença Sem Cartão
              </button>
              <button
                onClick={loadAll}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 shadow-2xs"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                Atualizar
              </button>
            </div>
          </div>

          {/* Barra de Seleção Personalizada (Turma + Disciplina + Espaço Especial + Exceção) */}
          <div className="bg-white rounded-xl border border-slate-300/90 shadow-xs">
            <div className="bg-slate-50 border-b border-slate-200 px-5 py-3 rounded-t-xl flex flex-wrap items-center justify-between gap-2">
              <span className="inline-flex items-center gap-2 text-xs font-bold text-slate-800">
                <BookOpenCheck className="h-4 w-4 text-[#14532D]" />
                Configuração da Aula em Andamento
              </span>
              <span className="text-xs text-slate-600">
                Disciplina ativa:{' '}
                <strong className={currentSlot || overrideDisciplina.trim() ? 'text-[#14532D]' : 'text-amber-700'}>
                  {effectiveDisciplina}
                </strong>
              </span>
            </div>

            <div className="p-5 grid grid-cols-1 lg:grid-cols-12 gap-4 items-end">
              <div className="lg:col-span-3 space-y-1.5">
                <label className="block text-xs font-bold text-slate-700">
                  Turma Ativa
                </label>
                <CustomSelect
                  value={activeTurma}
                  onChange={handleSelectActiveTurma}
                  searchable
                  searchPlaceholder="Buscar turma..."
                  options={turmaOptions}
                />
              </div>

              <div className="lg:col-span-4 space-y-1.5">
                <label className="block text-xs font-bold text-slate-700">
                  Aula vigente / Troca de disciplina
                </label>
                <div className="flex items-center gap-2">
                  <span className="inline-flex items-center gap-1.5 text-xs font-bold text-slate-700 whitespace-nowrap bg-slate-100 border border-slate-200 px-3 py-2.5 rounded-xl font-mono">
                    <Clock className="h-3.5 w-3.5 text-slate-500" />
                    {currentSlot
                      ? `${currentSlot.hora_inicio.slice(0, 5)}–${currentSlot.hora_fim.slice(0, 5)}`
                      : `${hhmm} (Sem aula)`}
                  </span>
                  <CustomSelect
                    className="flex-1"
                    value={overrideDisciplina}
                    onChange={setOverrideDisciplina}
                    searchable
                    searchPlaceholder="Buscar disciplina..."
                    options={[
                      {
                        value: '',
                        label: currentSlot
                          ? `Pela grade: ${currentSlot.disciplina}`
                          : 'Horário sem aula prevista',
                      },
                      ...allDisciplineOptions,
                    ]}
                  />
                </div>
              </div>

              <div className="lg:col-span-3 space-y-1.5">
                <label className="block text-xs font-bold text-slate-700">
                  Leitor USB 125 kHz (passar cartão)
                </label>
                <form onSubmit={handleCardScanSubmit} className="flex gap-2">
                  <input
                    ref={usbInputRef}
                    type="text"
                    value={cardInput}
                    onChange={(e) => setCardInput(e.target.value)}
                    placeholder="Aproxime o cartão do leitor..."
                    autoFocus
                    className="flex-1 rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-mono text-slate-900 focus:outline-none focus:ring-2 focus:ring-emerald-600/25 focus:border-emerald-700"
                  />
                </form>
              </div>

              <div className="lg:col-span-2 pb-0.5">
                <label className="flex items-center gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2.5 text-xs font-semibold text-slate-700 cursor-pointer select-none hover:bg-slate-100 transition-colors">
                  <input
                    type="checkbox"
                    checked={allowOtherClasses}
                    onChange={(e) => setAllowOtherClasses(e.target.checked)}
                    className="rounded border-slate-300 text-[#14532D] focus:ring-[#14532D]"
                  />
                  <span>Outra turma</span>
                </label>
              </div>
            </div>

            <div className="px-5 pb-4 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-3">
              <div className="flex items-center gap-2 text-xs text-slate-600">
                <span className="font-semibold">Espaço Especial:</span>
                <CustomSelect
                  className="w-64"
                  value={chamadaSpecialRoomFilter}
                  onChange={setChamadaSpecialRoomFilter}
                  options={specialRoomFilterOptions}
                />
              </div>
              {pendingCount > 0 && (
                <span className="text-xs font-semibold text-amber-800">
                  {pendingCount} leitura(s) aguardando envio neste computador
                </span>
              )}
            </div>
          </div>

          {/* Alerta de bloqueio de aluno de outra turma */}
          {(() => {
            const mismatch = turmaPresencas.find((p) => p.status === 'CLASS_MISMATCH');
            if (!mismatch) return null;
            return (
              <div className="rounded-xl border border-orange-200 bg-orange-50 px-4 py-3 text-xs text-orange-950 flex items-center gap-2.5">
                <AlertCircle className="h-4 w-4 text-orange-600 shrink-0" />
                <span className="font-medium">
                  {mismatch.observacao ||
                    `${mismatch.student_name || 'Aluno'} não pertence ao ${activeTurma} — turma cadastrada: ${mismatch.student_grade_class || 'outra turma'}`}
                </span>
              </div>
            );
          })()}

          {/* 4 KPIs EXCLUSIVOS da Turma Selecionada */}
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            <div className="bg-white rounded-2xl border border-slate-200 p-5">
              <p className="text-xs font-semibold text-slate-500">
                Alunos do {activeTurma}
              </p>
              <p className="mt-2 text-3xl font-bold tracking-tight text-slate-900">
                {turmaStudents.length}
              </p>
              <p className="mt-1 text-xs text-slate-400">
                {turmaGradesToday.length} aulas na grade de hoje
              </p>
            </div>

            <div className="bg-white rounded-2xl border border-slate-200 border-l-4 border-l-emerald-600 p-5">
              <p className="text-xs font-semibold text-slate-500">
                Presentes hoje ({activeTurma})
              </p>
              <div className="mt-2 flex items-baseline gap-2">
                <p className="text-3xl font-bold tracking-tight text-slate-900">
                  {turmaValidStudentIds.size}
                </p>
                {turmaStudents.length > 0 && (
                  <span className="text-xs font-bold text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded-full">
                    {Math.round(
                      (turmaValidStudentIds.size / turmaStudents.length) * 100
                    )}
                    %
                  </span>
                )}
              </div>
              <p className="mt-1 text-xs text-slate-400">
                {turmaPresencas.length} leitura(s) registradas na turma
              </p>
            </div>

            <div className="bg-white rounded-2xl border border-slate-200 p-5">
              <p className="text-xs font-semibold text-slate-500">
                Atrasos tolerados ({activeTurma})
              </p>
              <p className="mt-2 text-3xl font-bold tracking-tight text-slate-900">
                {turmaLateCount}
              </p>
              <p className="mt-1 text-xs text-slate-400">
                após tolerância inicial da aula
              </p>
            </div>

            <div className="bg-white rounded-2xl border border-slate-200 border-l-4 border-l-amber-500 p-5">
              {isSalaRole ? (
                <>
                  <p className="text-xs font-semibold text-slate-500">
                    Sem registro na aula
                  </p>
                  <p className="mt-2 text-3xl font-bold tracking-tight text-slate-900">
                    {Math.max(0, turmaStudents.length - turmaValidStudentIds.size)}
                  </p>
                  <p className="mt-1 text-xs text-slate-400">
                    ainda não passaram o cartão na sala
                  </p>
                </>
              ) : (
                <>
                  <p className="text-xs font-semibold text-slate-500">
                    Na escola × sem leitura na sala
                  </p>
                  <p className="mt-2 text-3xl font-bold tracking-tight text-slate-900">
                    {turmaAlerts.length}
                  </p>
                  <p className="mt-1 text-xs text-slate-400">
                    passaram na portaria, pendentes no {activeTurma}
                  </p>
                </>
              )}
            </div>
          </div>

          {/* Legenda dos Status */}
          <StatusLegendBox variant="salas" showSiga={!isSalaRole} />

          {/* Alerta Acionável da Turma (somente perfil Diretoria) */}
          {!isSalaRole && turmaAlerts.length > 0 && (
            <div className="rounded-2xl bg-amber-50/90 border border-amber-200 p-4 text-xs space-y-2.5">
              <div className="flex items-center gap-2 font-bold text-amber-950">
                <AlertCircle className="h-4 w-4 text-amber-600 shrink-0" />
                <span>
                  {turmaAlerts.length} aluno(s) do {activeTurma} entraram pela portaria hoje, mas ainda não passaram o cartão na sala:
                </span>
              </div>
              <div className="flex flex-wrap gap-2">
                {turmaAlerts.map((al) => (
                  <div
                    key={al.student_id}
                    className="inline-flex items-center gap-2 rounded-xl bg-white border border-amber-200 px-3 py-1.5 text-slate-800 shadow-2xs"
                  >
                    <strong className="font-semibold">{al.full_name}</strong>
                    <span className="text-slate-400 font-mono">
                      portaria {formatTimeBR(al.gate_entered_at).slice(0, 5)}
                    </span>
                    <button
                      onClick={() =>
                        handleQuickManualPresence(
                          al.student_id,
                          al.grade_class,
                          'Confirmado em sala pelo professor (entrou na portaria sem leitura USB)'
                        )
                      }
                      className="ml-1 rounded-lg bg-emerald-50 hover:bg-emerald-100 border border-emerald-200 px-2 py-0.5 text-[11px] font-bold text-emerald-800 transition-colors"
                    >
                      Confirmar em sala
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Tabela Exclusiva da Turma: Leituras Registradas vs Lista Nominal Completa */}
          <section className="bg-white rounded-2xl border border-slate-200 shadow-2xs overflow-hidden">
            <div className="px-5 py-4 border-b border-slate-100 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div className="inline-flex rounded-xl bg-slate-100 p-1 gap-1 self-start">
                <button
                  onClick={() => setChamadaSubView('leituras')}
                  className={`rounded-lg px-4 py-1.5 text-xs font-bold transition-all ${
                    chamadaSubView === 'leituras'
                      ? 'bg-white text-slate-900 shadow-2xs'
                      : 'text-slate-600 hover:text-slate-900'
                  }`}
                >
                  Leituras do {activeTurma} ({turmaPresencas.length})
                </button>
                <button
                  onClick={() => setChamadaSubView('nominal')}
                  className={`rounded-lg px-4 py-1.5 text-xs font-bold transition-all ${
                    chamadaSubView === 'nominal'
                      ? 'bg-white text-slate-900 shadow-2xs'
                      : 'text-slate-600 hover:text-slate-900'
                  }`}
                >
                  Lista Nominal da Turma ({turmaStudents.length})
                </button>
              </div>

              <span className="text-xs text-slate-500">
                Mostrando exclusivamente registros de <strong>{activeTurma}</strong>
              </span>
            </div>

            {chamadaSubView === 'leituras' ? (
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse">
                  <thead>
                    <tr className="border-b border-slate-100 bg-slate-50/50 text-[11px] font-bold uppercase tracking-wider text-slate-400">
                      <th className="py-3 px-5">Horário</th>
                      <th className="py-3 px-5">Aluno</th>
                      <th className="py-3 px-5">Sala</th>
                      <th className="py-3 px-5">Disciplina / Horário</th>
                      <th className="py-3 px-5">Situação</th>
                      {!isSalaRole && (
                        <th className="py-3 px-5 text-right">Diário SIGA</th>
                      )}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 text-sm">
                    {turmaPresencas.length === 0 ? (
                      <tr>
                        <td
                          colSpan={isSalaRole ? 5 : 6}
                          className="py-14 text-center text-sm text-slate-400"
                        >
                          Nenhuma leitura registrada para <strong>{activeTurma}</strong> hoje.
                        </td>
                      </tr>
                    ) : (
                      turmaPresencas.map((p) => {
                        const stCfg = STATUS_BADGE[p.status] || STATUS_BADGE.PRESENT;
                        const sgCfg =
                          SIGA_BADGE[p.siga_sync_status] || SIGA_BADGE.SKIPPED;
                        return (
                          <tr key={p.id} className="hover:bg-slate-50/70">
                            <td className="py-3.5 px-5 font-mono text-xs text-slate-600 whitespace-nowrap">
                              {formatTimeBR(p.occurred_at)}
                            </td>
                            <td className="py-3.5 px-5">
                              <p className="font-semibold text-slate-900">
                                {p.student_name || 'Cartão não vinculado'}
                              </p>
                              <p className="text-xs text-slate-400">
                                {p.enrollment_code || p.card_uid}
                                {p.observacao ? ` • ${p.observacao}` : ''}
                              </p>
                            </td>
                            <td className="py-3.5 px-5 text-xs text-slate-600">
                              {p.sala_nome}
                            </td>
                            <td className="py-3.5 px-5 text-xs text-slate-700">
                              {p.disciplina ? (
                                <>
                                  <span className="font-semibold text-slate-900">
                                    {p.disciplina}
                                  </span>
                                  <span className="block text-slate-400">
                                    {p.horario_aula}
                                  </span>
                                </>
                              ) : (
                                <span className="text-slate-400">Fora da grade</span>
                              )}
                            </td>
                            <td className="py-3.5 px-5 whitespace-nowrap">
                              <span
                                className={`inline-flex rounded-full border px-2.5 py-0.5 text-xs font-semibold ${stCfg.cls}`}
                              >
                                {stCfg.label}
                              </span>
                            </td>
                            {!isSalaRole && (
                              <td className="py-3.5 px-5 whitespace-nowrap text-right">
                                <span
                                  className={`inline-flex rounded-full border px-2.5 py-0.5 text-xs font-semibold ${sgCfg.cls}`}
                                >
                                  {sgCfg.label}
                                </span>
                              </td>
                            )}
                          </tr>
                        );
                      })
                    )}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse">
                  <thead>
                    <tr className="border-b border-slate-100 bg-slate-50/50 text-[11px] font-bold uppercase tracking-wider text-slate-400">
                      <th className="py-3 px-5">Aluno</th>
                      <th className="py-3 px-5">Matrícula</th>
                      <th className="py-3 px-5">Cartão RFID</th>
                      <th className="py-3 px-5">Status Hoje na Sala</th>
                      <th className="py-3 px-5 text-right">Ação Rápida</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 text-sm">
                    {turmaStudents.length === 0 ? (
                      <tr>
                        <td
                          colSpan={5}
                          className="py-14 text-center text-sm text-slate-400"
                        >
                          Nenhum aluno ativo cadastrado na turma {activeTurma}.
                        </td>
                      </tr>
                    ) : (
                      turmaStudents.map((st) => {
                        const isPresent = turmaValidStudentIds.has(st.id);
                        const inGateAlert = turmaAlerts.some(
                          (a) => a.student_id === st.id
                        );
                        return (
                          <tr key={st.id} className="hover:bg-slate-50/70">
                            <td className="py-3 px-5 font-semibold text-slate-900">
                              {st.full_name}
                            </td>
                            <td className="py-3 px-5 font-mono text-xs text-slate-500">
                              {st.enrollment_code}
                            </td>
                            <td className="py-3 px-5 font-mono text-xs text-slate-500">
                              {st.card_uid || 'Sem cartão'}
                            </td>
                            <td className="py-3 px-5">
                              {isPresent ? (
                                <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 border border-emerald-200 px-2.5 py-0.5 text-xs font-semibold text-emerald-800">
                                  <CheckCircle2 className="h-3.5 w-3.5" />
                                  Presente em sala
                                </span>
                              ) : inGateAlert ? (
                                <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 border border-amber-200 px-2.5 py-0.5 text-xs font-semibold text-amber-800">
                                  <AlertCircle className="h-3.5 w-3.5" />
                                  Na escola (sem leitura na sala)
                                </span>
                              ) : (
                                <span className="inline-flex rounded-full bg-slate-100 border border-slate-200 px-2.5 py-0.5 text-xs font-medium text-slate-500">
                                  Sem registro hoje
                                </span>
                              )}
                            </td>
                            <td className="py-3 px-5 text-right">
                              {!isPresent && (
                                <button
                                  onClick={() =>
                                    handleQuickManualPresence(
                                      st.id,
                                      st.grade_class,
                                      'Lançamento nominal direto na lista da turma'
                                    )
                                  }
                                  className="rounded-lg border border-slate-200 bg-white hover:bg-emerald-50 hover:border-emerald-200 hover:text-emerald-800 px-3 py-1 text-xs font-semibold text-slate-700 transition-colors"
                                >
                                  Marcar Presença
                                </button>
                              )}
                            </td>
                          </tr>
                        );
                      })
                    )}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}

      {/* ========================================================================
          VISÃO 2: GRADE HORÁRIA (/salas/grade) — CALENDÁRIO SEMANAL & BLOCOS
      ======================================================================== */}
      {mode === 'grade' && (
        <>
          <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
            <div>
              <p className="text-xs font-semibold uppercase tracking-wider text-emerald-700">
                Planejamento Pedagógico • {allGrades.length} horários ativos na escola
              </p>
              <h1 className="text-2xl font-bold tracking-tight text-slate-900 mt-1">
                Grade Horária — Calendário Semanal
              </h1>
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
              {/* Alternador Calendário Semanal vs Blocos por Turma */}
              <div className="inline-flex rounded-xl bg-white border border-slate-200 p-1 gap-1">
                <button
                  onClick={() => setGradeViewMode('calendario')}
                  className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-xs font-bold transition-all ${
                    gradeViewMode === 'calendario'
                      ? 'bg-emerald-700 text-white'
                      : 'text-slate-600 hover:text-slate-900'
                  }`}
                >
                  <CalendarDays className="h-3.5 w-3.5" />
                  Calendário Semanal
                </button>
                <button
                  onClick={() => setGradeViewMode('blocos')}
                  className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-xs font-bold transition-all ${
                    gradeViewMode === 'blocos'
                      ? 'bg-emerald-700 text-white'
                      : 'text-slate-600 hover:text-slate-900'
                  }`}
                >
                  <LayoutGrid className="h-3.5 w-3.5" />
                  Blocos por Turma
                </button>
              </div>

              {!isSalaRole && salas.length === 0 && (
                <button
                  onClick={handleSeed14Salas}
                  className="rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                >
                  Inicializar 14 Salas Padrão
                </button>
              )}

              {!isSalaRole && (
                <button
                  onClick={() => openNewGradeModal({ turma: gradeTurma })}
                  disabled={salas.length === 0}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-700 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-800 disabled:opacity-40 transition-colors"
                >
                  <Plus className="h-4 w-4" />
                  Nova Aula na Grade
                </button>
              )}
            </div>
          </div>

          {gradeViewMode === 'calendario' ? (
            <>
              {/* Barra de Filtro do Calendário */}
              <div className="bg-white rounded-2xl border border-slate-200 p-4 grid grid-cols-1 md:grid-cols-12 gap-4 items-end shadow-2xs">
                <div className="md:col-span-5 space-y-1">
                  <label className="block text-xs font-semibold text-slate-700">
                    Turma em exibição no calendário
                  </label>
                  <CustomSelect
                    value={gradeTurma}
                    onChange={(val) => {
                      setGradeTurma(val);
                      handleSelectActiveTurma(val);
                    }}
                    searchable
                    searchPlaceholder="Buscar turma..."
                    options={turmaOptions}
                  />
                </div>

                <div className="md:col-span-4 space-y-1">
                  <label className="inline-flex items-center gap-1.5 text-xs font-bold text-slate-700">
                    <MapPin className="h-3.5 w-3.5 text-[#14532D]" />
                    Filtrar por Sala Especial (opcional)
                  </label>
                  <CustomSelect
                    value={gradeSalaFilter}
                    onChange={setGradeSalaFilter}
                    options={specialRoomFilterOptions}
                  />
                </div>

                <div className="md:col-span-3 flex items-center justify-between md:justify-end gap-3 pb-1 text-xs text-slate-500">
                  <span>
                    <strong className="text-slate-900">{calendarData.totalClasses}</strong>{' '}
                    aulas/semana em <strong>{gradeTurma}</strong>
                  </span>
                </div>
              </div>

              {/* Matriz Visual do Calendário Semanal (Segunda a Sexta × Horários) */}
              <div className="bg-white rounded-2xl border border-slate-200 shadow-2xs overflow-hidden">
                <div className="overflow-x-auto">
                  <table className="w-full border-collapse min-w-[920px]">
                    <thead>
                      <tr className="border-b border-slate-200 bg-slate-50">
                        <th className="w-40 py-3.5 px-4 text-left text-xs font-bold uppercase tracking-wider text-slate-500 border-r border-slate-200 whitespace-nowrap">
                          Horário
                        </th>
                        {CALENDAR_DAYS.map((day) => {
                          const isToday = day.value === todayWeekday;
                          return (
                            <th
                              key={day.value}
                              className={`py-3.5 px-4 text-left border-r last:border-r-0 border-slate-200 ${
                                isToday ? 'bg-emerald-50/70' : ''
                              }`}
                            >
                              <div className="flex items-center justify-between gap-2">
                                <span
                                  className={`text-sm font-bold ${
                                    isToday ? 'text-emerald-900' : 'text-slate-800'
                                  }`}
                                >
                                  {day.label}
                                </span>
                                {isToday && (
                                  <span className="rounded-full bg-emerald-700 px-2 py-0.5 text-[10px] font-bold uppercase text-white">
                                    Hoje
                                  </span>
                                )}
                              </div>
                            </th>
                          );
                        })}
                      </tr>
                    </thead>

                    <tbody className="divide-y divide-slate-200">
                      {calendarData.slots.map((slot, idx) => {
                        const slotKey = `${slot.inicio}-${slot.fim}`;
                        return (
                          <tr key={slotKey} className="divide-x divide-slate-200">
                            {/* Coluna do Horário */}
                            <td className="py-4 px-4 bg-slate-50/70 align-middle whitespace-nowrap">
                              <span className="block text-[11px] font-bold uppercase tracking-wider text-slate-400">
                                {idx + 1}º Horário
                              </span>
                              <span className="mt-0.5 block font-mono text-xs sm:text-sm font-bold text-slate-800">
                                {slot.inicio} – {slot.fim}
                              </span>
                            </td>

                            {/* Células Seg..Sex */}
                            {CALENDAR_DAYS.map((day) => {
                              const items =
                                calendarData.cellLookup.get(
                                  `${day.value}|${slotKey}`
                                ) || [];
                              const isToday = day.value === todayWeekday;

                              return (
                                <td
                                  key={day.value}
                                  className={`p-2.5 align-top w-1/5 ${
                                    isToday ? 'bg-emerald-50/20' : 'bg-white'
                                  }`}
                                >
                                  {items.length === 0 ? (
                                    isSalaRole ? (
                                      <div className="w-full h-full min-h-[68px] rounded-xl bg-slate-50/70 border border-slate-100 flex items-center justify-center text-[11px] font-medium text-slate-400">
                                        Sem aula
                                      </div>
                                    ) : (
                                      <button
                                        type="button"
                                        onClick={() =>
                                          openNewGradeModal({
                                            turma: gradeTurma,
                                            dia: day.value,
                                            inicio: slot.inicio,
                                            fim: slot.fim,
                                          })
                                        }
                                        className="w-full h-full min-h-[78px] rounded-xl border border-dashed border-slate-200 hover:border-emerald-400 hover:bg-emerald-50/40 flex flex-col items-center justify-center gap-1 text-slate-400 hover:text-emerald-700 transition-all group"
                                      >
                                        <Plus className="h-4 w-4 opacity-60 group-hover:opacity-100" />
                                        <span className="text-[11px] font-medium">
                                          Sem aula • Adicionar
                                        </span>
                                      </button>
                                    )
                                  ) : (
                                    <div className="space-y-2">
                                      {items.map((g) => {
                                        const pal = getDisciplinePalette(
                                          g.disciplina
                                        );
                                        return (
                                          <div
                                            key={g.id}
                                            className={`group relative rounded-xl border p-3 transition-all ${pal.bg} ${pal.border}`}
                                          >
                                            <div className="flex items-start justify-between gap-2">
                                              <p
                                                className={`text-sm font-bold leading-snug ${pal.title}`}
                                              >
                                                {g.disciplina}
                                              </p>
                                              {!isSalaRole && (
                                                <button
                                                  type="button"
                                                  onClick={() =>
                                                    handleDeleteGrade(g.id)
                                                  }
                                                  title="Remover horário"
                                                  className="opacity-0 group-hover:opacity-100 p-1 rounded-md text-slate-400 hover:text-rose-600 hover:bg-white/80 transition-opacity"
                                                >
                                                  <Trash2 className="h-3.5 w-3.5" />
                                                </button>
                                              )}
                                            </div>

                                            {g.professor_nome && (
                                              <p className="mt-1 text-xs text-slate-600 truncate">
                                                {g.professor_nome}
                                              </p>
                                            )}

                                            <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                                              <span
                                                className={`inline-block rounded-md px-2 py-0.5 text-[11px] font-semibold ${pal.pill}`}
                                              >
                                                {SPECIAL_SHARED_ROOMS.find((sp) =>
                                                  matchesSpecialRoomFilter(
                                                    sp.codigo,
                                                    g.sala_codigo,
                                                    g.sala_nome
                                                  )
                                                )?.filterLabel || g.turma}
                                              </span>
                                            </div>
                                          </div>
                                        );
                                      })}
                                    </div>
                                  )}
                                </td>
                              );
                            })}
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </div>
            </>
          ) : (
            /* VISÃO EM BLOCOS POR TURMA (Educação Infantil -> Ensino Médio) */
            <div className="space-y-6">
              {SCHOOL_STAGES.map((stage) => (
                <div key={stage.id} className="space-y-3">
                  <h2 className="text-xs font-bold uppercase tracking-wider text-slate-600 border-b border-slate-200 pb-1.5">
                    {stage.label}
                  </h2>

                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                    {stage.classes.map((cls) => {
                      const clsGrades = allGrades.filter((g) => g.turma === cls);
                      const todayClsGrades = clsGrades
                        .filter((g) => g.dia_semana === todayWeekday)
                        .sort((a, b) =>
                          a.hora_inicio.localeCompare(b.hora_inicio)
                        );
                      const salaDefault = salas.find(
                        (s) => s.turma_padrao === cls
                      );

                      return (
                        <div
                          key={cls}
                          className="bg-white rounded-2xl border border-slate-200 p-5 flex flex-col justify-between hover:border-emerald-400 hover:shadow-sm transition-all"
                        >
                          <div>
                            <div className="flex items-center justify-between gap-2">
                              <h3 className="text-base font-bold text-slate-900">
                                {cls}
                              </h3>
                              <span className="rounded-full bg-emerald-50 border border-emerald-200 px-2.5 py-0.5 text-xs font-bold text-emerald-800">
                                {clsGrades.length} aulas/sem
                              </span>
                            </div>
                            <p className="mt-1 text-xs text-slate-500">
                              {salaDefault ? salaDefault.nome : 'Sala multiturma'}
                            </p>

                            <div className="mt-3 pt-3 border-t border-slate-100 space-y-1.5">
                              <p className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
                                Aulas de hoje ({todayClsGrades.length})
                              </p>
                              {todayClsGrades.length === 0 ? (
                                <p className="text-xs text-slate-400 italic">
                                  Sem aulas cadastradas hoje
                                </p>
                              ) : (
                                todayClsGrades.slice(0, 3).map((g) => (
                                  <div
                                    key={g.id}
                                    className="flex items-center justify-between text-xs text-slate-700"
                                  >
                                    <span className="truncate font-medium">
                                      {g.disciplina}
                                    </span>
                                    <span className="font-mono text-[11px] text-slate-400 shrink-0 ml-2">
                                      {g.hora_inicio.slice(0, 5)}
                                    </span>
                                  </div>
                                ))
                              )}
                            </div>
                          </div>

                          <button
                            type="button"
                            onClick={() => {
                              setGradeTurma(cls);
                              handleSelectActiveTurma(cls);
                              setGradeViewMode('calendario');
                            }}
                            className="mt-4 w-full rounded-xl bg-slate-100 hover:bg-emerald-700 hover:text-white py-2 text-xs font-bold text-slate-800 transition-colors"
                          >
                            Abrir Calendário Semanal
                          </button>
                        </div>
                      );
                    })}
                  </div>
                </div>
              ))}
            </div>
          )}
        </>
      )}

      {/* ========================================================================
          VISÃO 3: CONTROLE DA DIREÇÃO (/salas/direcao) — GESTÃO, RELATÓRIOS & AÇÕES
      ======================================================================== */}
      {mode === 'direcao' && (
        <>
          <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
            <div>
              <p className="text-xs font-semibold uppercase tracking-wider text-emerald-700">
                Visão Executiva da Escola •{' '}
                {summary ? formatDateOnlyBR(summary.school_date) : 'Hoje'}
              </p>
              <h1 className="text-2xl font-bold tracking-tight text-slate-900 mt-1">
                Controle da Direção & Coordenação Pedagógica
              </h1>
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
              <input
                type="date"
                value={direcaoDate}
                onChange={(e) => setDirecaoDate(e.target.value)}
                title="Filtrar dia para contingência e reenvio SIGA"
                className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 focus:outline-none focus:ring-2 focus:ring-emerald-600/20"
              />

              <CustomSelect
                className="w-48"
                value={direcaoTurma}
                onChange={setDirecaoTurma}
                searchable
                searchPlaceholder="Filtrar turma..."
                options={[
                  { value: '', label: 'Todas as turmas' },
                  ...turmaOptions,
                ]}
              />

              <button
                type="button"
                disabled={downloadingReport === 'contingencia-xlsx'}
                onClick={() => {
                  const params = new URLSearchParams();
                  if (direcaoDate) params.set('target_date', direcaoDate);
                  if (direcaoTurma) params.set('turma', direcaoTurma);
                  const qs = params.toString() ? `?${params.toString()}` : '';
                  handleDownloadServerReport(
                    'contingencia-xlsx',
                    `/api/v1/siga/export-contingencia.xlsx${qs}`,
                    `contingencia_siga_${direcaoTurma || 'todas'}_${direcaoDate || 'pendentes'}.xlsx`
                  );
                }}
                className="inline-flex items-center gap-1.5 rounded-xl border border-amber-300 bg-amber-50 px-3.5 py-2.5 text-xs font-bold text-amber-900 hover:bg-amber-100 disabled:opacity-50"
              >
                <Download className="h-3.5 w-3.5" />
                Contingência SIGA (.xlsx)
              </button>

              <button
                onClick={handleBatchRetrySiga}
                disabled={batchRetrying}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
              >
                <RotateCw
                  className={`h-3.5 w-3.5 text-emerald-700 ${
                    batchRetrying ? 'animate-spin' : ''
                  }`}
                />
                Reenfileirar Falhas SIGA
              </button>

              <button
                onClick={loadAll}
                className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900 px-4 py-2.5 text-xs font-semibold text-white hover:bg-slate-800"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                Atualizar Painel
              </button>
            </div>
          </div>

          {/* 4 Fundamentos Estratégicos da Escola */}
          {(() => {
            const validPres = summary?.presencas_validas_hoje ?? 0;
            const lateAll = summary?.atrasos_hoje ?? 0;
            const missingAll = summary?.missing_in_classroom_alerts.length ?? 0;
            const punctualityRate =
              validPres > 0
                ? Math.round(((validPres - lateAll) / validPres) * 100)
                : 100;
            const salasWithReads = salas.filter((s) => s.presencas_hoje > 0).length;
            const topLateTurma = [...classBreakdown].sort(
              (a, b) => b.lateCount - a.lateCount
            )[0];

            return (
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                <div className="bg-white rounded-2xl border border-slate-200 border-l-4 border-l-emerald-600 p-5">
                  <p className="text-xs font-semibold text-slate-500">
                    Presenças Confirmadas em Sala
                  </p>
                  <p className="mt-2 text-3xl font-bold text-slate-900">
                    {validPres}
                  </p>
                  <p className="mt-1 text-xs text-slate-500">
                    em {summary?.total_grades_hoje ?? 0} aulas programadas hoje
                  </p>
                </div>

                <div className="bg-white rounded-2xl border border-slate-200 border-l-4 border-l-amber-500 p-5">
                  <p className="text-xs font-semibold text-slate-500">
                    Evasão Interna (Portaria × Sala)
                  </p>
                  <p className="mt-2 text-3xl font-bold text-slate-900">
                    {missingAll}
                  </p>
                  <p className="mt-1 text-xs text-slate-500">
                    {missingAll === 0
                      ? '100% dos alunos na escola estão em sala'
                      : 'entraram na portaria e não leram na sala'}
                  </p>
                </div>

                <div className="bg-white rounded-2xl border border-slate-200 border-l-4 border-l-sky-600 p-5">
                  <p className="text-xs font-semibold text-slate-500">
                    Índice de Pontualidade nas Aulas
                  </p>
                  <div className="mt-2 flex items-baseline gap-2">
                    <p className="text-3xl font-bold text-slate-900">
                      {punctualityRate}%
                    </p>
                    <span className="text-xs text-amber-700 font-semibold">
                      ({lateAll} atrasos)
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-slate-500 truncate">
                    {topLateTurma && topLateTurma.lateCount > 0
                      ? `Maior atenção: ${topLateTurma.turma} (${topLateTurma.lateCount})`
                      : 'Sem concentração crítica de atrasos'}
                  </p>
                </div>

                <div className="bg-white rounded-2xl border border-slate-200 border-l-4 border-l-indigo-600 p-5">
                  <p className="text-xs font-semibold text-slate-500">
                    Leitores USB & Diário SIGA
                  </p>
                  <div className="mt-2 flex items-baseline gap-2">
                    <p className="text-3xl font-bold text-slate-900">
                      {salasWithReads}/{salas.length || 14}
                    </p>
                    <span className="text-xs text-slate-500">salas c/ leitura</span>
                  </div>
                  <p className="mt-1 text-xs text-slate-500">
                    SIGA: {summary?.siga_sincronizados ?? 0} OK •{' '}
                    {summary?.siga_pendentes ?? 0} fila •{' '}
                    <span
                      className={
                        (summary?.siga_falhas ?? 0) > 0
                          ? 'text-rose-600 font-bold'
                          : ''
                      }
                    >
                      {summary?.siga_falhas ?? 0} falhas
                    </span>
                  </p>
                </div>
              </div>
            );
          })()}

          {/* Central de Relatórios & Planilhas Formatadas (.XLSX e .PDF) da Direção */}
          <div className="bg-white rounded-xl border border-slate-300/90 shadow-xs overflow-hidden">
            <div className="bg-slate-50 border-b border-slate-200 px-5 py-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
              <div className="flex items-center gap-2.5">
                <FileSpreadsheet className="h-4 w-4 text-[#14532D]" />
                <div>
                  <h2 className="text-sm font-bold text-slate-900">
                    Planilhas Formatadas (.XLSX) e Relatórios da Direção
                  </h2>
                  <p className="text-xs text-slate-500">
                    Arquivos prontos com cabeçalho institucional, filtros automáticos e colunas ajustadas para o Excel.
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => navigate('/analytics')}
                className="inline-flex items-center gap-1 text-xs font-bold text-[#14532D] hover:text-emerald-900 self-start sm:self-auto"
              >
                <span>Dashboards por período e Power BI</span>
                <ArrowUpRight className="h-3.5 w-3.5" />
              </button>
            </div>

            <div className="p-5 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5">
              <button
                type="button"
                disabled={downloadingReport === 'chamada-xlsx'}
                onClick={() =>
                  handleDownloadServerReport(
                    'chamada-xlsx',
                    `/api/v1/salas/export-chamada.xlsx${
                      summary?.school_date
                        ? `?target_date=${summary.school_date}`
                        : ''
                    }`,
                    'chamada_salas_ces.xlsx'
                  )
                }
                className="group flex items-center justify-between gap-3 rounded-xl border border-slate-300/90 bg-white hover:border-[#14532D] hover:bg-emerald-50/35 px-4 py-3.5 text-left shadow-2xs transition-all disabled:opacity-50"
              >
                <div className="flex items-center gap-3 min-w-0">
                  <FileSpreadsheet className="h-5 w-5 text-[#14532D] shrink-0" />
                  <div className="min-w-0">
                    <span className="block text-xs font-bold text-slate-900 truncate">
                      Chamada das Salas
                    </span>
                    <span className="block text-[11px] text-slate-500 truncate mt-0.5">
                      Planilha Excel (.xlsx)
                    </span>
                  </div>
                </div>
                <Download className="h-4 w-4 text-slate-400 group-hover:text-[#14532D] shrink-0" />
              </button>

              <button
                type="button"
                disabled={downloadingReport === 'turmas-xlsx'}
                onClick={() =>
                  handleDownloadServerReport(
                    'turmas-xlsx',
                    `/api/v1/salas/export-turmas.xlsx${
                      summary?.school_date
                        ? `?target_date=${summary.school_date}`
                        : ''
                    }`,
                    'frequencia_turmas_ces.xlsx'
                  )
                }
                className="group flex items-center justify-between gap-3 rounded-xl border border-slate-300/90 bg-white hover:border-[#14532D] hover:bg-emerald-50/35 px-4 py-3.5 text-left shadow-2xs transition-all disabled:opacity-50"
              >
                <div className="flex items-center gap-3 min-w-0">
                  <Users className="h-5 w-5 text-[#14532D] shrink-0" />
                  <div className="min-w-0">
                    <span className="block text-xs font-bold text-slate-900 truncate">
                      Frequência por Turma
                    </span>
                    <span className="block text-[11px] text-slate-500 truncate mt-0.5">
                      Consolidado 16 turmas (.xlsx)
                    </span>
                  </div>
                </div>
                <Download className="h-4 w-4 text-slate-400 group-hover:text-[#14532D] shrink-0" />
              </button>

              <button
                type="button"
                disabled={downloadingReport === 'pdf'}
                onClick={() =>
                  handleDownloadServerReport(
                    'pdf',
                    `/api/v1/reports/eod-dashboard?format=pdf${
                      summary?.school_date
                        ? `&target_date=${summary.school_date}`
                        : ''
                    }`,
                    'fechamento_diario_sarom.pdf'
                  )
                }
                className="group flex items-center justify-between gap-3 rounded-xl border border-slate-300/90 bg-white hover:border-[#14532D] hover:bg-emerald-50/35 px-4 py-3.5 text-left shadow-2xs transition-all disabled:opacity-50"
              >
                <div className="flex items-center gap-3 min-w-0">
                  <FileText className="h-5 w-5 text-amber-700 shrink-0" />
                  <div className="min-w-0">
                    <span className="block text-xs font-bold text-slate-900 truncate">
                      Fechamento do Dia
                    </span>
                    <span className="block text-[11px] text-slate-500 truncate mt-0.5">
                      Relatório executivo (.pdf)
                    </span>
                  </div>
                </div>
                <Download className="h-4 w-4 text-slate-400 group-hover:text-[#14532D] shrink-0" />
              </button>

              <button
                type="button"
                disabled={downloadingReport === 'xlsx'}
                onClick={() =>
                  handleDownloadServerReport(
                    'xlsx',
                    `/api/v1/reports/export?format=xlsx${
                      summary?.school_date
                        ? `&start_date=${summary.school_date}&end_date=${summary.school_date}`
                        : ''
                    }`,
                    'auditoria_portaria_sarom.xlsx'
                  )
                }
                className="group flex items-center justify-between gap-3 rounded-xl border border-slate-300/90 bg-white hover:border-[#14532D] hover:bg-emerald-50/35 px-4 py-3.5 text-left shadow-2xs transition-all disabled:opacity-50"
              >
                <div className="flex items-center gap-3 min-w-0">
                  <FileSpreadsheet className="h-5 w-5 text-slate-700 shrink-0" />
                  <div className="min-w-0">
                    <span className="block text-xs font-bold text-slate-900 truncate">
                      Auditoria da Portaria
                    </span>
                    <span className="block text-[11px] text-slate-500 truncate mt-0.5">
                      Entradas e saídas (.xlsx)
                    </span>
                  </div>
                </div>
                <Download className="h-4 w-4 text-slate-400 group-hover:text-[#14532D] shrink-0" />
              </button>
            </div>
          </div>

          <StatusLegendBox variant="salas" showSiga />

          {/* Alerta Geral de Evasão Interna (Toda a Escola) com Ação em 1 Clique */}
          {summary && summary.missing_in_classroom_alerts.length > 0 && (
            <div className="rounded-2xl bg-amber-50/90 border border-amber-200 p-5 text-xs space-y-3">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2 font-bold text-amber-950">
                  <AlertCircle className="h-4 w-4 text-amber-600 shrink-0" />
                  <span>
                    Alerta de Controle Interno: {summary.missing_in_classroom_alerts.length}{' '}
                    aluno(s) passaram pela Portaria hoje, mas ainda não registraram presença em nenhuma sala:
                  </span>
                </div>
              </div>
              <div className="flex flex-wrap gap-2">
                {summary.missing_in_classroom_alerts.map((al) => (
                  <div
                    key={al.student_id}
                    className="inline-flex items-center gap-2 rounded-xl bg-white border border-amber-200 px-3 py-1.5 text-slate-800 shadow-2xs"
                  >
                    <strong className="font-semibold">{al.full_name}</strong>
                    <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] font-semibold text-slate-600">
                      {al.grade_class}
                    </span>
                    <span className="text-slate-400 font-mono">
                      portaria {formatTimeBR(al.gate_entered_at).slice(0, 5)}
                    </span>
                    <button
                      onClick={() =>
                        handleQuickManualPresence(
                          al.student_id,
                          al.grade_class,
                          'Regularizado pela Direção no painel de controle interno'
                        )
                      }
                      className="rounded-lg bg-emerald-50 hover:bg-emerald-100 border border-emerald-200 px-2 py-0.5 text-[11px] font-bold text-emerald-800 transition-colors"
                    >
                      Confirmar presença
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Painel Gerencial com 3 Sub-visões da Direção */}
          <section className="bg-white rounded-2xl border border-slate-200 shadow-2xs overflow-hidden">
            <div className="px-5 py-4 border-b border-slate-100 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div className="inline-flex flex-wrap rounded-xl bg-slate-100 p-1 gap-1 self-start">
                <button
                  onClick={() => setDirecaoTab('turmas')}
                  className={`rounded-lg px-4 py-1.5 text-xs font-bold transition-all ${
                    direcaoTab === 'turmas'
                      ? 'bg-white text-slate-900 shadow-2xs'
                      : 'text-slate-600 hover:text-slate-900'
                  }`}
                >
                  Frequência por Turma ({ALL_STANDARD_CLASSES.length})
                </button>
                <button
                  onClick={() => setDirecaoTab('salas')}
                  className={`rounded-lg px-4 py-1.5 text-xs font-bold transition-all ${
                    direcaoTab === 'salas'
                      ? 'bg-white text-slate-900 shadow-2xs'
                      : 'text-slate-600 hover:text-slate-900'
                  }`}
                >
                  14 Salas & Leitores USB ({salas.length})
                </button>
                <button
                  onClick={() => setDirecaoTab('siga')}
                  className={`rounded-lg px-4 py-1.5 text-xs font-bold transition-all ${
                    direcaoTab === 'siga'
                      ? 'bg-white text-slate-900 shadow-2xs'
                      : 'text-slate-600 hover:text-slate-900'
                  }`}
                >
                  Auditoria Fila SIGA ({sigaLogs.length})
                </button>
              </div>

              <div className="flex items-center gap-2">
                {direcaoTab === 'salas' && (
                  <button
                    onClick={() => setShowSalaModal(true)}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                  >
                    <Plus className="h-3.5 w-3.5" />
                    Nova Sala
                  </button>
                )}

                {direcaoTab === 'siga' && (
                  <CustomSelect
                    className="w-52"
                    value={sigaStatusFilter}
                    onChange={setSigaStatusFilter}
                    options={[
                      { value: '', label: 'Todos os status SIGA' },
                      { value: 'FAILED', label: 'Apenas Falhas (FAILED)' },
                      { value: 'PENDING', label: 'Na Fila (PENDING)' },
                      { value: 'DRY_RUN', label: 'Simulados (DRY_RUN)' },
                      { value: 'SUCCESS', label: 'Confirmados (SUCCESS)' },
                    ]}
                  />
                )}
              </div>
            </div>

            {/* ABA DIREÇÃO 1: RAIO-X CONSOLIDADO POR TURMA */}
            {direcaoTab === 'turmas' && (
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse">
                  <thead>
                    <tr className="border-b border-slate-100 bg-slate-50/60 text-[11px] font-bold uppercase tracking-wider text-slate-400">
                      <th className="py-3 px-5">Turma</th>
                      <th className="py-3 px-5">Sala Padrão</th>
                      <th className="py-3 px-5 text-center">Matriculados</th>
                      <th className="py-3 px-5 text-center">Presentes em Sala</th>
                      <th className="py-3 px-5 text-center">Atrasos</th>
                      <th className="py-3 px-5 text-center">Sem Leitura Sala</th>
                      <th className="py-3 px-5 w-52">Frequência Hoje</th>
                      <th className="py-3 px-5 text-right">Ação</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 text-sm">
                    {classBreakdown.map((row) => (
                      <tr key={row.turma} className="hover:bg-slate-50/70">
                        <td className="py-3.5 px-5 font-bold text-slate-900">
                          {row.turma}
                        </td>
                        <td className="py-3.5 px-5 text-xs text-slate-600">
                          {row.salaNome}
                        </td>
                        <td className="py-3.5 px-5 text-center font-mono text-xs text-slate-700">
                          {row.enrolledCount}
                        </td>
                        <td className="py-3.5 px-5 text-center font-mono text-xs font-bold text-emerald-700">
                          {row.presentCount}
                        </td>
                        <td className="py-3.5 px-5 text-center font-mono text-xs text-amber-700">
                          {row.lateCount}
                        </td>
                        <td className="py-3.5 px-5 text-center">
                          {row.missingInRoom.length > 0 ? (
                            <span className="inline-flex rounded-full bg-amber-100 px-2.5 py-0.5 text-xs font-bold text-amber-900">
                              {row.missingInRoom.length} alerta(s)
                            </span>
                          ) : (
                            <span className="text-xs text-slate-400">0</span>
                          )}
                        </td>
                        <td className="py-3.5 px-5">
                          <div className="flex items-center gap-2.5">
                            <div className="flex-1 h-2 rounded-full bg-slate-100 overflow-hidden">
                              <div
                                className={`h-full rounded-full ${
                                  row.rate >= 75
                                    ? 'bg-emerald-600'
                                    : row.rate >= 40
                                    ? 'bg-amber-500'
                                    : 'bg-slate-300'
                                }`}
                                style={{ width: `${Math.min(100, row.rate)}%` }}
                              />
                            </div>
                            <span className="font-mono text-xs font-bold text-slate-700 w-10 text-right">
                              {row.rate}%
                            </span>
                          </div>
                        </td>
                        <td className="py-3.5 px-5 text-right whitespace-nowrap">
                          <button
                            type="button"
                            onClick={() => {
                              handleSelectActiveTurma(row.turma);
                              navigate('/salas');
                            }}
                            className="rounded-lg border border-slate-200 bg-white hover:bg-emerald-700 hover:text-white hover:border-emerald-700 px-3 py-1.5 text-xs font-bold text-slate-700 transition-colors"
                          >
                            Abrir Chamada
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {/* ABA DIREÇÃO 2: MAPA DAS 14 SALAS USB */}
            {direcaoTab === 'salas' && (
              <div className="p-5 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4">
                {salas.map((s) => {
                  const hasActivity = s.presencas_hoje > 0;
                  return (
                    <div
                      key={s.id}
                      className="rounded-2xl border border-slate-200 p-4 flex flex-col justify-between hover:border-slate-300 transition-all bg-white"
                    >
                      <div>
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono text-xs font-bold text-emerald-800 bg-emerald-50 border border-emerald-200 px-2.5 py-0.5 rounded-lg">
                            {s.codigo}
                          </span>
                          <span
                            className={`inline-flex items-center gap-1.5 text-[11px] font-semibold ${
                              hasActivity ? 'text-emerald-700' : 'text-slate-400'
                            }`}
                          >
                            <span
                              className={`h-2 w-2 rounded-full ${
                                hasActivity ? 'bg-emerald-500' : 'bg-slate-300'
                              }`}
                            />
                            {hasActivity ? 'Ativa hoje' : 'Aguardando'}
                          </span>
                        </div>
                        <h3 className="mt-3 text-sm font-bold text-slate-900">
                          {s.nome}
                        </h3>
                        <p className="text-xs text-slate-500 mt-0.5">
                          Turma padrão: <strong>{s.turma_padrao || 'Multiturma'}</strong>
                        </p>
                        {s.last_read_at && (
                          <p className="text-[11px] text-slate-400 mt-1">
                            Última leitura: {formatTimeBR(s.last_read_at)}
                          </p>
                        )}
                      </div>

                      <div className="mt-4 pt-3 border-t border-slate-100 flex items-center justify-between text-xs">
                        <span className="text-slate-500">
                          {s.grades_count} aulas/sem
                        </span>
                        <span className="font-bold text-slate-800">
                          {s.presencas_hoje} presenças hoje
                        </span>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}

            {/* ABA DIREÇÃO 3: AUDITORIA FILA SIGA */}
            {direcaoTab === 'siga' && (
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse">
                  <thead>
                    <tr className="border-b border-slate-100 bg-slate-50/60 text-[11px] font-bold uppercase tracking-wider text-slate-400">
                      <th className="py-3 px-5">Data/Hora</th>
                      <th className="py-3 px-5">Aluno</th>
                      <th className="py-3 px-5">Turma / Disciplina</th>
                      <th className="py-3 px-5">Status SIGA</th>
                      <th className="py-3 px-5">HTTP / Retorno</th>
                      <th className="py-3 px-5 text-right">Ação</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 text-sm">
                    {(() => {
                      const filteredLogs = sigaStatusFilter
                        ? sigaLogs.filter((l) => l.status === sigaStatusFilter)
                        : sigaLogs;
                      if (filteredLogs.length === 0) {
                        return (
                          <tr>
                            <td
                              colSpan={6}
                              className="py-14 text-center text-sm text-slate-400"
                            >
                              Nenhum registro encontrado na fila SIGA para este filtro.
                            </td>
                          </tr>
                        );
                      }
                      return filteredLogs.map((log) => {
                        const cfg = SIGA_BADGE[log.status] || SIGA_BADGE.PENDING;
                        return (
                          <tr key={log.id} className="hover:bg-slate-50/70">
                            <td className="py-3 px-5 text-xs text-slate-500 whitespace-nowrap">
                              {formatDateTimeBR(log.created_at)}
                            </td>
                            <td className="py-3 px-5">
                              <p className="text-xs font-bold text-slate-900">
                                {log.student_name}
                              </p>
                              <p className="font-mono text-[11px] text-slate-400">
                                {log.enrollment_code}
                              </p>
                            </td>
                            <td className="py-3 px-5 text-xs text-slate-700">
                              {log.turma} • <strong>{log.disciplina}</strong>
                            </td>
                            <td className="py-3 px-5 whitespace-nowrap">
                              <span
                                className={`inline-flex rounded-full border px-2.5 py-0.5 text-xs font-semibold ${cfg.cls}`}
                              >
                                {cfg.label} ({log.attempts}x)
                              </span>
                            </td>
                            <td className="py-3 px-5 text-xs text-slate-500 max-w-xs truncate">
                              {log.http_status ? `HTTP ${log.http_status} — ` : ''}
                              {log.error_message ||
                                log.response_summary ||
                                'Aguardando worker'}
                            </td>
                            <td className="py-3 px-5 text-right whitespace-nowrap">
                              {log.status !== 'SUCCESS' && (
                                <button
                                  disabled={retryingLogId === log.id}
                                  onClick={() => handleRetrySiga(log.id)}
                                  className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-40"
                                >
                                  <RotateCw
                                    className={`h-3 w-3 ${
                                      retryingLogId === log.id ? 'animate-spin' : ''
                                    }`}
                                  />
                                  Reenviar
                                </button>
                              )}
                            </td>
                          </tr>
                        );
                      });
                    })()}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}

      {/* ========================================================================
          MODAL: NOVA AULA NA GRADE HORÁRIA (com CustomSelect)
      ======================================================================== */}
      {showGradeModal && (
        <div className="fixed inset-0 z-50 bg-slate-900/45 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-lg w-full p-6 shadow-2xl border border-slate-200">
            <div className="flex items-center justify-between">
              <h3 className="text-base font-bold text-slate-900">
                Adicionar Aula na Grade Horária
              </h3>
              <button
                onClick={() => setShowGradeModal(false)}
                className="text-slate-400 hover:text-slate-700"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <form onSubmit={handleCreateGrade} className="mt-4 space-y-4">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Turma
                  </label>
                  <CustomSelect
                    value={grTurma}
                    onChange={(val) => {
                      setGrTurma(val);
                      const found = salas.find((s) => s.turma_padrao === val);
                      if (found) setGrSalaId(String(found.id));
                    }}
                    searchable
                    options={turmaOptions}
                  />
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Sala ou Espaço Especial
                  </label>
                  <CustomSelect
                    value={grSalaId}
                    onChange={setGrSalaId}
                    searchable
                    options={modalSalaOptions}
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Disciplina
                  </label>
                  <CustomSelect
                    value={grDisc}
                    onChange={setGrDisc}
                    searchable
                    options={allDisciplineOptions}
                  />
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Professor (opcional)
                  </label>
                  <input
                    type="text"
                    value={grProf}
                    onChange={(e) => setGrProf(e.target.value)}
                    placeholder="Ex.: Prof. Marcos"
                    className="w-full rounded-xl border border-slate-200 px-3.5 py-2 text-xs font-medium focus:outline-none focus:ring-2 focus:ring-emerald-600/20"
                  />
                </div>
              </div>

              <div className="grid grid-cols-3 gap-3">
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Dia da semana
                  </label>
                  <CustomSelect
                    value={String(grDia)}
                    onChange={(v) => setGrDia(Number(v))}
                    options={WEEKDAYS.map((w) => ({
                      value: String(w.value),
                      label: w.label,
                    }))}
                  />
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Início
                  </label>
                  <input
                    type="time"
                    required
                    value={grInicio}
                    onChange={(e) => setGrInicio(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs font-semibold"
                  />
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Término
                  </label>
                  <input
                    type="time"
                    required
                    value={grFim}
                    onChange={(e) => setGrFim(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs font-semibold"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Código do Diário no SIGA Activesoft (opcional)
                </label>
                <input
                  type="text"
                  value={grSigaId}
                  onChange={(e) => setGrSigaId(e.target.value)}
                  placeholder="Ex.: DIARIO-1435-MAT-6EF"
                  className="w-full rounded-xl border border-slate-200 px-3.5 py-2 text-xs font-mono"
                />
              </div>

              <div className="flex justify-end gap-2 pt-3">
                <button
                  type="button"
                  onClick={() => setShowGradeModal(false)}
                  className="rounded-xl px-4 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-100"
                >
                  Cancelar
                </button>
                <button
                  type="submit"
                  className="rounded-xl bg-emerald-700 px-4 py-2 text-xs font-bold text-white hover:bg-emerald-800"
                >
                  Salvar no Calendário
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* ========================================================================
          MODAL: PRESENÇA MANUAL EM SALA (ALUNO SEM CARTÃO)
      ======================================================================== */}
      {showManualModal && (
        <div className="fixed inset-0 z-50 bg-slate-900/45 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-md w-full p-6 shadow-2xl border border-slate-200">
            <div className="flex items-center justify-between">
              <h3 className="text-base font-bold text-slate-900">
                Presença Manual — {activeTurma}
              </h3>
              <button
                onClick={() => setShowManualModal(false)}
                className="text-slate-400 hover:text-slate-700"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <form onSubmit={handleSubmitManualModal} className="mt-4 space-y-4">
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Aluno do {activeTurma}
                </label>
                <CustomSelect
                  value={manualStudentId}
                  onChange={setManualStudentId}
                  searchable
                  searchPlaceholder="Buscar aluno pelo nome..."
                  options={turmaStudents.map((s) => ({
                    value: String(s.id),
                    label: `${s.full_name} (${s.enrollment_code})`,
                  }))}
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Motivo / Observação
                </label>
                <input
                  type="text"
                  value={manualObs}
                  onChange={(e) => setManualObs(e.target.value)}
                  className="w-full rounded-xl border border-slate-200 px-3.5 py-2 text-xs"
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowManualModal(false)}
                  className="rounded-xl px-4 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-100"
                >
                  Cancelar
                </button>
                <button
                  type="submit"
                  disabled={!manualStudentId}
                  className="rounded-xl bg-emerald-700 px-4 py-2 text-xs font-bold text-white hover:bg-emerald-800 disabled:opacity-40"
                >
                  Confirmar Presença
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* ========================================================================
          MODAL: CADASTRAR NOVA SALA
      ======================================================================== */}
      {showSalaModal && (
        <div className="fixed inset-0 z-50 bg-slate-900/45 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-md w-full p-6 shadow-2xl border border-slate-200">
            <div className="flex items-center justify-between">
              <h3 className="text-base font-bold text-slate-900">
                Cadastrar Sala de Aula
              </h3>
              <button
                onClick={() => setShowSalaModal(false)}
                className="text-slate-400 hover:text-slate-700"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <form onSubmit={handleCreateSala} className="mt-4 space-y-4">
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Código Identificador (`SALA_ID` no PC da sala)
                </label>
                <input
                  type="text"
                  required
                  value={sCodigo}
                  onChange={(e) => setSCodigo(e.target.value)}
                  className="w-full rounded-xl border border-slate-200 px-3.5 py-2 text-xs font-mono"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Nome da Sala
                </label>
                <input
                  type="text"
                  required
                  value={sNome}
                  onChange={(e) => setSNome(e.target.value)}
                  placeholder="Ex.: Sala 15 — Laboratório"
                  className="w-full rounded-xl border border-slate-200 px-3.5 py-2 text-xs"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Turma Padrão
                </label>
                <CustomSelect
                  value={sTurma}
                  onChange={setSTurma}
                  searchable
                  options={[
                    { value: '', label: 'Sem turma fixa (Multiturma)' },
                    ...turmaOptions,
                  ]}
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowSalaModal(false)}
                  className="rounded-xl px-4 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-100"
                >
                  Cancelar
                </button>
                <button
                  type="submit"
                  className="rounded-xl bg-emerald-700 px-4 py-2 text-xs font-bold text-white hover:bg-emerald-800"
                >
                  Criar Sala
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}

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
  Lock,
  MapPin,
  Plus,
  RefreshCw,
  RotateCw,
  Trash2,
  Undo2,
  Unlock,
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
  getStoredToken,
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
  getClockSkewMinutes,
  getServerNow,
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
  ProfessorDisciplinaItem,
  SalaItem,
  SigaSyncStatus,
  Student,
  SyncSigaLogItem,
  User,
} from '../types';

type DirecaoTabKey = 'turmas' | 'professores' | 'salas' | 'siga';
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
    keywords: ['artes', 'arte'],
  },
] as const;

function matchesSpecialRoomFilter(
  filterCode: string,
  salaCodigo?: string | null,
  salaNome?: string | null,
  disciplina?: string | null,
  localAula?: string | null
): boolean {
  if (!filterCode) return true;
  const spec = SPECIAL_SHARED_ROOMS.find((r) => r.codigo === filterCode);
  if (!spec) return true;
  const codeNorm = (salaCodigo || '').trim().toLowerCase();
  const nameNorm = (salaNome || '').trim().toLowerCase();
  const discNorm = (disciplina || '').trim().toLowerCase();
  const localNorm = (localAula || '').trim().toLowerCase();
  if (codeNorm === spec.codigo) return true;
  return spec.keywords.some(
    (kw) =>
      codeNorm.includes(kw) ||
      nameNorm.includes(kw) ||
      discNorm.includes(kw) ||
      localNorm.includes(kw)
  );
}

function autoSpaceCodeForDiscipline(disciplina?: string | null): string {
  const norm = (disciplina || '').trim().toLowerCase();
  if (!norm) return '';
  if (norm.includes('gomaker') || norm.includes('go maker')) return 'gomaker';
  if (norm.includes('informática') || norm.includes('informatica')) return 'sala-informatica';
  if (norm === 'arte' || norm === 'artes' || norm.startsWith('arte ') || norm.startsWith('artes ')) {
    return 'sala-artes';
  }
  return '';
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
  FAILED_REVIEW: {
    label: 'Vínculo SIGA pendente',
    cls: 'bg-amber-50 text-amber-800 border-amber-200',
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

  // Utilitários de data/hora atual
  const now = getServerNow();
  const hhmm = `${String(now.getHours()).padStart(2, '0')}:${String(
    now.getMinutes()
  ).padStart(2, '0')}`;
  const todayWeekday = now.getDay() === 0 ? 6 : now.getDay() - 1;

  // Estado persistente e travado por computador da turma ativa
  const [activeTurma, setActiveTurma] = useState<string>(() => {
    try {
      return localStorage.getItem('ces_sarom_active_turma') || '6º Ano EF';
    } catch {
      return '6º Ano EF';
    }
  });
  const [turmaLocked, setTurmaLocked] = useState<boolean>(() => {
    try {
      const savedLock = localStorage.getItem('ces_sarom_turma_locked');
      if (savedLock !== null) return savedLock === 'true';
      return Boolean(localStorage.getItem('ces_sarom_active_turma'));
    } catch {
      return false;
    }
  });
  const [overrideDisciplina, setOverrideDisciplina] = useState<string>('');
  const [allowOtherClasses, setAllowOtherClasses] = useState<boolean>(false);
  const [repeatSlots, setRepeatSlots] = useState<string>(() => {
    try {
      return localStorage.getItem('ces_sarom_repeat_slots') || '0';
    } catch {
      return '0';
    }
  });
  const [localAulaSpace, setLocalAulaSpace] = useState<string>('');
  const [substituteTeacher, setSubstituteTeacher] = useState<string>('');
  const [professoresList, setProfessoresList] = useState<ProfessorDisciplinaItem[]>([]);
  const [savingProfKey, setSavingProfKey] = useState<string | null>(null);
  const [profDrafts, setProfDrafts] = useState<Record<string, string>>({});
  const [usbFocused, setUsbFocused] = useState<boolean>(true);
  const [lastUsbActivityAt, setLastUsbActivityAt] = useState<number>(() => Date.now());
  const [usbIdleMinutes, setUsbIdleMinutes] = useState<number>(0);
  const [chamadaSubView, setChamadaSubView] = useState<ChamadaSubView>('leituras');
  const [chamadaSpecialRoomFilter, setChamadaSpecialRoomFilter] = useState<string>('');

  // Modal de dupla confirmação para Desfazer Presença em Sala
  const [undoTarget, setUndoTarget] = useState<PresencaAulaItem | null>(null);
  const [undoingPresence, setUndoingPresence] = useState<boolean>(false);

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
  const [mobileGradeDay, setMobileGradeDay] = useState<number>(() =>
    todayWeekday <= 4 ? todayWeekday : 0
  );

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
  const [manualDisciplina, setManualDisciplina] = useState<string>('');
  const [manualObs, setManualObs] = useState<string>('Aluno sem cartão RFID na sala');

  const isCoarsePointer =
    typeof window !== 'undefined' &&
    typeof window.matchMedia === 'function' &&
    window.matchMedia('(pointer: coarse)').matches;

  const notify = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast((c) => (c === msg ? null : c)), 4500);
  };

  // Restaura a turma fixada do IndexedDB caso o localStorage do navegador tenha sido limpo
  useEffect(() => {
    let hasLocal = false;
    try {
      hasLocal = Boolean(localStorage.getItem('ces_sarom_active_turma'));
    } catch {
      hasLocal = false;
    }
    if (!hasLocal) {
      loadOfflineCache<string>('pinned_turma').then((cachedTurma) => {
        if (cachedTurma) {
          setActiveTurma(cachedTurma);
          setGradeTurma(cachedTurma);
          setTurmaLocked(true);
          try {
            localStorage.setItem('ces_sarom_active_turma', cachedTurma);
            localStorage.setItem('ces_sarom_turma_locked', 'true');
          } catch {
            // ignore storage errors
          }
        }
      });
    } else {
      saveOfflineCache('pinned_turma', activeTurma);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleToggleTurmaLock = (nextLocked: boolean) => {
    setTurmaLocked(nextLocked);
    try {
      localStorage.setItem('ces_sarom_turma_locked', nextLocked ? 'true' : 'false');
    } catch {
      // ignore storage errors
    }
    if (nextLocked) {
      saveOfflineCache('pinned_turma', activeTurma);
    }
  };

  const handleSelectActiveTurma = (turma: string) => {
    setActiveTurma(turma);
    setGradeTurma(turma);
    setOverrideDisciplina('');
    setTurmaLocked(true);
    try {
      localStorage.setItem('ces_sarom_active_turma', turma);
      localStorage.setItem('ces_sarom_turma_locked', 'true');
    } catch {
      // ignore storage errors
    }
    saveOfflineCache('pinned_turma', turma);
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
      const [sumData, salasData, presData, gradesData, logsData, studentsData, profsData] =
        await Promise.all([
          apiRequest<ClassroomSummary>('/api/v1/salas/resumo'),
          apiRequest<SalaItem[]>('/api/v1/salas'),
          apiRequest<PresencaAulaItem[]>('/api/v1/salas/presencas?limit=500'),
          apiRequest<GradeHorariaItem[]>('/api/v1/salas/grades'),
          isSalaRole
            ? Promise.resolve([] as SyncSigaLogItem[])
            : apiRequest<SyncSigaLogItem[]>('/api/v1/siga/logs?limit=150'),
          apiRequest<Student[]>('/api/v1/students?is_active=true'),
          apiRequest<ProfessorDisciplinaItem[]>('/api/v1/salas/professores').catch(
            () => [] as ProfessorDisciplinaItem[]
          ),
        ]);

      setSummary(sumData);
      setSalas(salasData);
      setPresencas(presData);
      setAllGrades(gradesData);
      setSigaLogs(logsData);
      setStudents(studentsData);
      setProfessoresList(profsData);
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

  // Item 8: Guardião de Foco e Monitor de Atividade do Leitor USB HID em /salas
  useEffect(() => {
    if (mode !== 'chamada' || isCoarsePointer) return;

    const keepUsbFocused = () => {
      if (showManualModal || showGradeModal || showSalaModal || Boolean(undoTarget)) {
        return;
      }
      const active = document.activeElement;
      const isInteractive =
        active &&
        (active.tagName === 'INPUT' ||
          active.tagName === 'TEXTAREA' ||
          active.tagName === 'SELECT' ||
          active.getAttribute('contenteditable') === 'true');
      if (!isInteractive && usbInputRef.current) {
        usbInputRef.current.focus({ preventScroll: true });
      }
      setUsbFocused(document.activeElement === usbInputRef.current);
      setUsbIdleMinutes(
        Math.floor((Date.now() - lastUsbActivityAt) / 60000)
      );
    };

    const timer = setInterval(keepUsbFocused, 3500);
    return () => clearInterval(timer);
  }, [
    mode,
    isCoarsePointer,
    showManualModal,
    showGradeModal,
    showSalaModal,
    undoTarget,
    lastUsbActivityAt,
  ]);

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
    localAulaSpace === 'gomaker' && !overrideDisciplina.trim()
      ? 'Atividade GoMaker'
      : overrideDisciplina.trim() || currentSlot?.disciplina || 'Sem aula na grade';

  const titularProfessorAtual = useMemo(() => {
    const found = professoresList.find(
      (p) =>
        p.turma === activeTurma &&
        p.disciplina.toLowerCase() === effectiveDisciplina.toLowerCase()
    );
    return found?.professor_nome || currentSlot?.professor_nome || null;
  }, [professoresList, activeTurma, effectiveDisciplina, currentSlot]);

  const handleChangeRepeatSlots = (val: string) => {
    setRepeatSlots(val);
    try {
      localStorage.setItem('ces_sarom_repeat_slots', val);
    } catch {
      // ignore
    }
  };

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
        const isGoMakerView = localAulaSpace === 'gomaker' || chamadaSpecialRoomFilter === 'gomaker';
        const belongsToTurma =
          isGoMakerView
            ? matchesSpecialRoomFilter('gomaker', p.sala_codigo, p.sala_nome, p.disciplina, p.local_aula)
            : p.student_grade_class === activeTurma || p.turma_aula === activeTurma;
        if (!belongsToTurma) return false;
        return matchesSpecialRoomFilter(
          chamadaSpecialRoomFilter,
          p.sala_codigo,
          p.sala_nome,
          p.disciplina,
          p.local_aula
        );
      }),
    [presencas, activeTurma, chamadaSpecialRoomFilter, localAulaSpace]
  );

  const turmaLatestValidPresenceByStudent = useMemo(() => {
    const map = new Map<number, PresencaAulaItem>();
    for (const p of turmaPresencas) {
      if (
        p.student_id &&
        (p.status === 'PRESENT' || p.status === 'LATE') &&
        !map.has(p.student_id)
      ) {
        map.set(p.student_id, p);
      }
    }
    return map;
  }, [turmaPresencas]);
  const turmaValidStudentIds = useMemo(
    () => new Set<number>(turmaLatestValidPresenceByStudent.keys()),
    [turmaLatestValidPresenceByStudent]
  );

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
    setLastUsbActivityAt(Date.now());
    setUsbIdleMinutes(0);
    const nowIso = getServerNow().toISOString();
    const schoolDate = summary?.school_date || nowIso.slice(0, 10);
    const salaTarget = activeSalaForTurma?.codigo || 'sala-01';
    const effectiveLocal =
      localAulaSpace || autoSpaceCodeForDiscipline(effectiveDisciplina) || undefined;
    const idemKey = buildClassroomIdempotencyKey({
      schoolDate,
      turmaEfetiva: localAulaSpace === 'gomaker' ? 'gomaker' : activeTurma,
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
      allow_other_classes: allowOtherClasses || localAulaSpace === 'gomaker',
      repeat_slots: Number(repeatSlots) || 0,
      local_aula: effectiveLocal,
      substitute_teacher: substituteTeacher.trim() || undefined,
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
      const jwt = getStoredToken();
      const headers: Record<string, string> = {
        'Content-Type': 'application/json',
        'X-Device-Code': 'salas-usb-hid-hub',
        'X-Idempotency-Key': idemKey,
      };
      if (jwt) {
        headers['Authorization'] = `Bearer ${jwt}`;
      }
      const resp = await fetch('/api/v1/salas/leitura', {
        method: 'POST',
        headers,
        body: JSON.stringify(payload),
        signal: controller.signal,
      });
      clearTimeout(timer);

      if (!resp.ok) {
        if (resp.status >= 500) {
          await queueOffline();
        } else if (resp.status === 401 || resp.status === 403) {
          const count = await enqueueReading({
            idempotency_key: idemKey,
            timestamp_leitura: nowIso,
            turma_efetiva: activeTurma,
            disciplina_efetiva: effectiveDisciplina,
            payload,
            created_at: nowIso,
          });
          setPendingCount(count);
          setSyncState('auth_error');
          playOfflineAlertBeep();
          notify('Sessão expirada — leitura salva localmente; faça login para sincronizar.');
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
          const repExtra =
            item.replicated_slots && item.replicated_slots > 0
              ? ` (+${item.replicated_slots} horário(s) seguido(s))`
              : '';
          notify(`Presença registrada: ${item.student_name}${repExtra}`);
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

  const openManualPresenceModal = (preselectedStudentId?: number, defaultObs?: string) => {
    if (preselectedStudentId) {
      setManualStudentId(String(preselectedStudentId));
    } else if (turmaStudents.length > 0 && !manualStudentId) {
      setManualStudentId(String(turmaStudents[0].id));
    }
    setManualDisciplina(overrideDisciplina.trim() || currentSlot?.disciplina || '');
    if (defaultObs) {
      setManualObs(defaultObs);
    }
    setShowManualModal(true);
  };

  const handleQuickManualPresence = async (
    studentId: number,
    studentTurma: string,
    obsText = 'Presença confirmada manualmente pela coordenação/professor',
    explicitDisciplina?: string
  ) => {
    const activeSlotForStudent =
      allGrades.find(
        (g) =>
          g.turma === studentTurma &&
          g.dia_semana === todayWeekday &&
          g.is_active &&
          g.hora_inicio.slice(0, 5) <= hhmm &&
          hhmm <= g.hora_fim.slice(0, 5)
      ) || null;

    const chosenDisc = (
      explicitDisciplina ??
      (studentTurma === activeTurma ? overrideDisciplina : '')
    ).trim();

    // Se estiver fora do horário regular (ex.: 17h) e nenhuma disciplina foi selecionada,
    // abre o modal pré-selecionando o aluno para o professor escolher a matéria exata (nunca puxa aula das 07h!).
    if (!activeSlotForStudent && !chosenDisc) {
      if (studentTurma === activeTurma) {
        openManualPresenceModal(studentId, obsText);
        notify('Horário fora da grade: escolha a disciplina da aula para registrar a presença.');
      } else {
        notify(`Sem aula na grade agora (${hhmm}) para ${studentTurma}. Abra a chamada da turma e selecione a disciplina.`);
      }
      return;
    }

    const salaId =
      activeSlotForStudent?.sala_id ||
      salas.find((s) => s.turma_padrao === studentTurma)?.id ||
      salas[0]?.id;

    if (!salaId) {
      notify('Nenhuma sala ativa encontrada.');
      return;
    }

    const overrideToSend =
      chosenDisc && chosenDisc !== activeSlotForStudent?.disciplina
        ? chosenDisc
        : !activeSlotForStudent
        ? chosenDisc
        : null;

    try {
      await apiRequest('/api/v1/salas/presencas/manual', {
        method: 'POST',
        body: JSON.stringify({
          sala_id: salaId,
          grade_horaria_id: activeSlotForStudent ? activeSlotForStudent.id : null,
          student_id: studentId,
          active_turma: studentTurma,
          override_disciplina: overrideToSend,
          observacao: obsText,
          repeat_slots: Number(repeatSlots) || 0,
          local_aula:
            localAulaSpace || autoSpaceCodeForDiscipline(chosenDisc || activeSlotForStudent?.disciplina) || null,
          substitute_teacher: substituteTeacher.trim() || null,
        }),
      });
      const discLabel = chosenDisc || activeSlotForStudent?.disciplina || 'Aula';
      notify(`Presença registrada em ${discLabel}.`);
      setShowManualModal(false);
      await loadAll();
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Falha ao lançar presença manual.');
    }
  };

  const handleSubmitManualModal = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!manualStudentId) return;
    await handleQuickManualPresence(
      Number(manualStudentId),
      activeTurma,
      manualObs,
      manualDisciplina
    );
  };

  const handleConfirmUndoPresence = async () => {
    if (!undoTarget || undoingPresence) return;
    setUndoingPresence(true);
    try {
      await apiRequest(`/api/v1/salas/presencas/${undoTarget.id}`, {
        method: 'DELETE',
      });
      const removedName = undoTarget.student_name || undoTarget.card_uid;
      setUndoTarget(null);
      notify(`Presença desfeita para ${removedName}.`);
      await loadAll();
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Não foi possível desfazer a presença.');
    } finally {
      setUndoingPresence(false);
      setTimeout(() => usbInputRef.current?.focus(), 30);
    }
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

  const handleSaveProfessorTitular = async (
    turma: string,
    disciplina: string,
    professorNome: string
  ) => {
    const key = `${turma}|${disciplina}`;
    setSavingProfKey(key);
    try {
      await apiRequest('/api/v1/salas/professores', {
        method: 'PUT',
        body: JSON.stringify({
          turma,
          disciplina,
          professor_nome: professorNome.trim() || null,
          apply_to_grades: true,
        }),
      });
      notify(`Professor titular de ${disciplina} (${turma}) atualizado.`);
      await loadAll();
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Erro ao salvar professor.');
    } finally {
      setSavingProfKey(null);
    }
  };

  // ============================================================================
  // CÁLCULO DA MATRIZ DO CALENDÁRIO SEMANAL (/salas/grade)
  // Quando filtrado por Sala Especial (Informática, Artes, GoMaker), exibe
  // TODAS as aulas daquela sala (incluindo disciplinas Informática e Artes de qualquer turma)!
  // ============================================================================
  const calendarData = useMemo(() => {
    const filtered = allGrades.filter((g) => {
      if (gradeSalaFilter) {
        return matchesSpecialRoomFilter(
          gradeSalaFilter,
          g.sala_codigo,
          g.sala_nome,
          g.disciplina
        );
      }
      return g.turma === gradeTurma;
    });

    const slotMap = new Map<string, { inicio: string; fim: string }>();
    if (gradeSalaFilter) {
      // Ao filtrar por sala especial, mantém o calendário semanal inteiro (todos os 6 horários padrão)
      for (const s of DEFAULT_MORNING_SLOTS) {
        slotMap.set(`${s.inicio}-${s.fim}`, { inicio: s.inicio, fim: s.fim });
      }
    }
    for (const g of filtered) {
      const ini = g.hora_inicio.slice(0, 5);
      const fim = g.hora_fim.slice(0, 5);
      slotMap.set(`${ini}-${fim}`, { inicio: ini, fim });
    }

    if (slotMap.size === 0) {
      const isAfternoon =
        gradeTurma.includes('Maternal') ||
        (gradeTurma.includes('Período') && filtered.length === 0 && false);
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
    <div className="space-y-5 sm:space-y-6">
      {/* Aviso de relógio do computador desajustado (usa horário do servidor) */}
      {mode === 'chamada' && getClockSkewMinutes() >= 2 && (
        <div className="rounded-xl border border-amber-300 bg-amber-50 px-3.5 py-2.5 text-xs font-semibold text-amber-950">
          O relógio deste computador está {getClockSkewMinutes()} min diferente do servidor. O
          sistema já usa o horário oficial nas chamadas — avise o suporte para ajustar o Windows.
        </div>
      )}

      {/* Faixa Fixa Persistente de Status Offline / Sincronização (sem roubar foco) */}
      {(syncState === 'done' ||
        syncState === 'syncing' ||
        syncState === 'auth_error' ||
        !isOnline ||
        pendingCount > 0) && (
        <div
          role="status"
          aria-live="polite"
          className={`rounded-xl border px-3.5 sm:px-4 py-3 text-xs font-semibold flex flex-col sm:flex-row sm:items-center justify-between gap-2.5 sm:gap-3 ${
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
              className="self-start sm:self-auto rounded-lg bg-white border border-slate-300 px-3 py-1.5 sm:py-1 text-xs font-bold text-slate-800 hover:bg-slate-50 shrink-0"
            >
              Sincronizar agora
            </button>
          )}
        </div>
      )}

      {toast && (
        <div className="fixed bottom-20 md:bottom-5 left-4 right-4 sm:left-auto sm:right-5 z-50 rounded-xl bg-slate-900 text-white px-4 py-3 text-xs font-medium shadow-xl flex items-center justify-between gap-3 pointer-events-auto">
          <span>{toast}</span>
          <button
            type="button"
            tabIndex={-1}
            onClick={() => setToast(null)}
            className="text-slate-400 hover:text-white p-0.5"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      {/* ========================================================================
          VISÃO 1: CHAMADA DA TURMA (/salas) — 100% ISOLADA NA TURMA SELECIONADA
      ======================================================================== */}
      {mode === 'chamada' && (
        <>
          {/* Cabeçalho da Turma Ativa */}
          <div className="flex flex-col md:flex-row md:items-center justify-between gap-3.5 sm:gap-4">
            <div>
              <div className="flex flex-wrap items-center gap-1.5 sm:gap-2">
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
              <h1 className="text-xl sm:text-2xl font-bold tracking-tight text-slate-900 mt-2">
                Frequência da Turma — {activeTurma}
              </h1>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <button
                onClick={() => openManualPresenceModal()}
                className="flex-1 sm:flex-initial min-h-[42px] sm:min-h-0 inline-flex items-center justify-center gap-2 rounded-xl sm:rounded-lg bg-[#14532D] px-4 py-2 text-xs font-bold text-white hover:bg-emerald-900 shadow-2xs transition-colors touch-manipulation"
              >
                <UserPlus className="h-4 w-4 shrink-0" />
                <span>Presença Sem Cartão</span>
              </button>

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
                  className="flex-1 sm:flex-initial min-h-[42px] sm:min-h-0 inline-flex items-center justify-center gap-2 rounded-xl sm:rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-bold text-slate-800 hover:border-[#14532D] hover:text-[#14532D] shadow-2xs disabled:opacity-50 transition-colors touch-manipulation"
                >
                  <FileSpreadsheet className="h-4 w-4 text-[#14532D] shrink-0" />
                  <span>Planilha (.xlsx)</span>
                </button>
              )}

              <button
                onClick={loadAll}
                title="Atualizar dados"
                className="min-h-[42px] sm:min-h-0 inline-flex items-center justify-center gap-1.5 rounded-xl sm:rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 shadow-2xs touch-manipulation"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                <span className="hidden sm:inline">Atualizar</span>
              </button>
            </div>
          </div>

          {/* Barra de Seleção Personalizada (Turma + Disciplina + Leitor USB + Espaço Especial) */}
          <div className="bg-white rounded-2xl sm:rounded-xl border border-slate-300/90 shadow-xs">
            <div className="bg-slate-50 border-b border-slate-200 px-4 sm:px-5 py-3 rounded-t-2xl sm:rounded-t-xl flex flex-wrap items-center justify-between gap-2">
              <span className="inline-flex items-center gap-2 text-xs font-bold text-slate-800">
                <BookOpenCheck className="h-4 w-4 text-[#14532D]" />
                Configuração da Aula em Andamento
              </span>
              <span className="text-xs text-slate-600">
                Disciplina ativa:{' '}
                <strong
                  className={
                    currentSlot || overrideDisciplina.trim()
                      ? 'text-[#14532D]'
                      : 'text-amber-700'
                  }
                >
                  {effectiveDisciplina}
                </strong>
              </span>
            </div>

            <div className="p-4 sm:p-5 grid grid-cols-1 lg:grid-cols-12 gap-3.5 sm:gap-4 items-end">
              <div className="lg:col-span-3 space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <label className="inline-flex items-center gap-1.5 text-xs font-bold text-slate-700">
                    <span>Turma Ativa</span>
                    {turmaLocked && (
                      <span className="inline-flex items-center gap-1 rounded-md bg-emerald-100 px-1.5 py-0.5 text-[10px] font-extrabold text-emerald-900">
                        <Lock className="h-2.5 w-2.5" />
                        Fixada neste PC
                      </span>
                    )}
                  </label>
                  <button
                    type="button"
                    tabIndex={-1}
                    onClick={() => handleToggleTurmaLock(!turmaLocked)}
                    className={`inline-flex items-center gap-1 rounded-lg px-2 py-0.5 text-[11px] font-bold transition-colors touch-manipulation ${
                      turmaLocked
                        ? 'text-slate-500 hover:text-emerald-800 hover:bg-slate-100'
                        : 'bg-amber-100 text-amber-900 hover:bg-amber-200'
                    }`}
                    title={
                      turmaLocked
                        ? 'Destravar temporariamente para trocar a sala deste computador'
                        : 'Fixar turma novamente neste computador'
                    }
                  >
                    {turmaLocked ? (
                      <>
                        <Unlock className="h-3 w-3" />
                        <span>Trocar sala</span>
                      </>
                    ) : (
                      <>
                        <Lock className="h-3 w-3" />
                        <span>Fixar sala</span>
                      </>
                    )}
                  </button>
                </div>
                <CustomSelect
                  value={activeTurma}
                  onChange={handleSelectActiveTurma}
                  disabled={turmaLocked}
                  searchable
                  searchPlaceholder="Buscar turma..."
                  options={turmaOptions}
                />
              </div>

              <div className="lg:col-span-4 space-y-1.5">
                <label className="block text-xs font-bold text-slate-700">
                  Aula vigente / Troca de disciplina
                </label>
                <div className="flex flex-col sm:flex-row sm:items-center gap-2">
                  <span className="inline-flex items-center gap-1.5 text-xs font-bold text-slate-700 whitespace-nowrap bg-slate-100 border border-slate-200 px-3 py-2 sm:py-2.5 rounded-xl font-mono self-start sm:self-auto">
                    <Clock className="h-3.5 w-3.5 text-slate-500" />
                    {currentSlot
                      ? `${currentSlot.hora_inicio.slice(0, 5)}–${currentSlot.hora_fim.slice(0, 5)}`
                      : `${hhmm} (Sem aula)`}
                  </span>
                  <CustomSelect
                    className="flex-1 w-full"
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
                <div className="flex items-center justify-between gap-2">
                  <label className="block text-xs font-bold text-slate-700">
                    Leitor USB 125 kHz (passar cartão)
                  </label>
                  {!isCoarsePointer && (
                    <button
                      type="button"
                      tabIndex={-1}
                      onClick={() => usbInputRef.current?.focus()}
                      className={`inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[10px] font-bold transition-colors ${
                        !usbFocused
                          ? 'bg-amber-100 text-amber-900'
                          : usbIdleMinutes >= 35
                          ? 'bg-amber-50 text-amber-800 border border-amber-200'
                          : 'bg-emerald-50 text-emerald-800'
                      }`}
                      title="O cursor volta automaticamente para este campo para o leitor USB funcionar"
                    >
                      <span
                        className={`h-1.5 w-1.5 rounded-full ${
                          !usbFocused || usbIdleMinutes >= 35
                            ? 'bg-amber-500'
                            : 'bg-emerald-500'
                        }`}
                      />
                      <span>
                        {!usbFocused
                          ? 'Focar leitor'
                          : usbIdleMinutes >= 35
                          ? `Sem atividade (${usbIdleMinutes}m)`
                          : 'Leitor pronto'}
                      </span>
                    </button>
                  )}
                </div>
                <form onSubmit={handleCardScanSubmit} className="flex gap-2">
                  <input
                    ref={usbInputRef}
                    type="text"
                    value={cardInput}
                    onFocus={() => setUsbFocused(true)}
                    onBlur={() => setUsbFocused(false)}
                    onChange={(e) => {
                      setCardInput(e.target.value);
                      setLastUsbActivityAt(Date.now());
                    }}
                    placeholder="Aproxime o cartão do leitor..."
                    autoFocus={!isCoarsePointer}
                    className="flex-1 min-h-[42px] sm:min-h-[38px] rounded-xl border border-slate-300 bg-white px-3 py-2 text-base sm:text-xs font-mono text-slate-900 focus:outline-none focus:ring-2 focus:ring-emerald-600/25 focus:border-emerald-700"
                  />
                  {cardInput.trim().length > 0 && (
                    <button
                      type="submit"
                      tabIndex={-1}
                      disabled={scanningCard}
                      className="rounded-xl bg-emerald-700 px-3 py-2 text-xs font-bold text-white shrink-0 hover:bg-emerald-800"
                    >
                      Ler
                    </button>
                  )}
                </form>
              </div>

              <div className="lg:col-span-2 pb-0.5">
                <label className="min-h-[42px] sm:min-h-0 flex items-center gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-xs font-semibold text-slate-700 cursor-pointer select-none hover:bg-slate-100 transition-colors touch-manipulation">
                  <input
                    type="checkbox"
                    checked={allowOtherClasses}
                    onChange={(e) => setAllowOtherClasses(e.target.checked)}
                    className="h-4 w-4 rounded border-slate-300 text-[#14532D] focus:ring-[#14532D]"
                  />
                  <span>Permitir outra turma</span>
                </label>
              </div>
            </div>

            <div className="px-4 sm:px-5 pb-4 border-t border-slate-100 pt-3.5 space-y-3">
              <div className="grid grid-cols-1 md:grid-cols-12 gap-3 items-end">
                {/* Item 6: Chamada repetida fixa */}
                <div className="md:col-span-4 space-y-1">
                  <label className="block text-[11px] font-bold text-slate-600">
                    Validade da leitura (aulas seguidas)
                  </label>
                  <CustomSelect
                    value={repeatSlots}
                    onChange={handleChangeRepeatSlots}
                    options={[
                      { value: '0', label: 'Apenas este horário' },
                      { value: '1', label: ' Aula dupla (este + próximo horário)' },
                      { value: '2', label: '3 horários seguidos' },
                      { value: '-1', label: 'Todas as aulas restantes de hoje' },
                    ]}
                  />
                </div>

                {/* Item 9: Local da aula hoje (Informática, Artes, GoMaker) */}
                <div className="md:col-span-4 space-y-1">
                  <label className="block text-[11px] font-bold text-slate-600">
                    Local da aula hoje (sem destravar a sala)
                  </label>
                  <CustomSelect
                    value={
                      localAulaSpace || autoSpaceCodeForDiscipline(effectiveDisciplina)
                    }
                    onChange={setLocalAulaSpace}
                    options={[
                      { value: '', label: `Sala padrão (${activeTurma})` },
                      {
                        value: 'sala-informatica',
                        label: 'Sala de Informática (obs. na aula)',
                      },
                      {
                        value: 'sala-artes',
                        label: 'Sala de Artes (obs. na aula)',
                      },
                      {
                        value: 'gomaker',
                        label: 'GoMaker (Reunião / Multiturmas)',
                      },
                    ]}
                  />
                </div>

                {/* Item 11: Professor substituto (gera observação com o titular) */}
                <div className="md:col-span-4 space-y-1">
                  <label className="block text-[11px] font-bold text-slate-600 truncate">
                    Professor(a) substituto(a){' '}
                    {titularProfessorAtual && (
                      <span className="font-normal text-slate-400">
                        (Titular: {titularProfessorAtual})
                      </span>
                    )}
                  </label>
                  <input
                    type="text"
                    value={substituteTeacher}
                    onChange={(e) => setSubstituteTeacher(e.target.value)}
                    placeholder="Opcional: nome do(a) substituto(a)..."
                    className="w-full min-h-[42px] sm:min-h-[38px] rounded-xl border border-slate-200 bg-white px-3 py-2 text-base sm:text-xs text-slate-800 placeholder:text-slate-400 focus:outline-none focus:border-emerald-600"
                  />
                </div>
              </div>

              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs text-slate-600 pt-1">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="font-bold text-slate-700 mr-1">Filtrar por sala:</span>
                  {[
                    { code: '', label: 'Todas' },
                    { code: 'gomaker', label: 'GoMaker' },
                    { code: 'sala-informatica', label: 'Informática' },
                    { code: 'sala-artes', label: 'Artes' },
                  ].map((opt) => {
                    const active = chamadaSpecialRoomFilter === opt.code;
                    return (
                      <button
                        key={opt.code || 'all'}
                        type="button"
                        onClick={() => setChamadaSpecialRoomFilter(opt.code)}
                        className={`rounded-lg px-3 py-1.5 text-xs font-bold transition-all touch-manipulation ${
                          active
                            ? 'bg-[#14532D] text-white shadow-2xs'
                            : 'bg-slate-100 text-slate-700 hover:bg-slate-200/80'
                        }`}
                      >
                        {opt.label}
                      </button>
                    );
                  })}
                </div>
                {pendingCount > 0 && (
                  <span className="text-xs font-semibold text-amber-800">
                    {pendingCount} leitura(s) aguardando envio neste computador
                  </span>
                )}
              </div>
            </div>
          </div>

          {/* Alerta de bloqueio de aluno de outra turma */}
          {(() => {
            const mismatch = turmaPresencas.find((p) => p.status === 'CLASS_MISMATCH');
            if (!mismatch) return null;
            return (
              <div className="rounded-xl border border-orange-200 bg-orange-50 px-4 py-3 text-xs text-orange-950 flex items-start sm:items-center gap-2.5">
                <AlertCircle className="h-4 w-4 text-orange-600 shrink-0 mt-0.5 sm:mt-0" />
                <span className="font-medium">
                  {mismatch.observacao ||
                    `${mismatch.student_name || 'Aluno'} não pertence ao ${activeTurma} — turma cadastrada: ${mismatch.student_grade_class || 'outra turma'}`}
                </span>
              </div>
            );
          })()}

          {/* 4 KPIs EXCLUSIVOS da Turma Selecionada */}
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4">
            <div className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5">
              <p className="text-xs font-semibold text-slate-500">
                Alunos do {activeTurma}
              </p>
              <p className="mt-1.5 sm:mt-2 text-2xl sm:text-3xl font-bold tracking-tight text-slate-900 tabular-nums">
                {turmaStudents.length}
              </p>
              <p className="mt-1 text-[11px] sm:text-xs text-slate-400">
                {turmaGradesToday.length} aulas na grade hoje
              </p>
            </div>

            <div className="bg-white rounded-2xl border border-slate-200 border-l-4 border-l-emerald-600 p-4 sm:p-5">
              <p className="text-xs font-semibold text-slate-500">
                Presentes hoje
              </p>
              <div className="mt-1.5 sm:mt-2 flex items-baseline gap-2">
                <p className="text-2xl sm:text-3xl font-bold tracking-tight text-slate-900 tabular-nums">
                  {turmaValidStudentIds.size}
                </p>
                {turmaStudents.length > 0 && (
                  <span className="text-[11px] sm:text-xs font-bold text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded-full">
                    {Math.round(
                      (turmaValidStudentIds.size / turmaStudents.length) * 100
                    )}
                    %
                  </span>
                )}
              </div>
              <p className="mt-1 text-[11px] sm:text-xs text-slate-400">
                {turmaPresencas.length} leitura(s) na turma
              </p>
            </div>

            <div className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5">
              <p className="text-xs font-semibold text-slate-500">
                Atrasos tolerados
              </p>
              <p className="mt-1.5 sm:mt-2 text-2xl sm:text-3xl font-bold tracking-tight text-slate-900 tabular-nums">
                {turmaLateCount}
              </p>
              <p className="mt-1 text-[11px] sm:text-xs text-slate-400">
                após tolerância inicial
              </p>
            </div>

            <div className="bg-white rounded-2xl border border-slate-200 border-l-4 border-l-amber-500 p-4 sm:p-5">
              {isSalaRole ? (
                <>
                  <p className="text-xs font-semibold text-slate-500">
                    Sem registro na aula
                  </p>
                  <p className="mt-1.5 sm:mt-2 text-2xl sm:text-3xl font-bold tracking-tight text-slate-900 tabular-nums">
                    {Math.max(0, turmaStudents.length - turmaValidStudentIds.size)}
                  </p>
                  <p className="mt-1 text-[11px] sm:text-xs text-slate-400">
                    ainda sem leitura na sala
                  </p>
                </>
              ) : (
                <>
                  <p className="text-xs font-semibold text-slate-500">
                    Portaria × sem sala
                  </p>
                  <p className="mt-1.5 sm:mt-2 text-2xl sm:text-3xl font-bold tracking-tight text-slate-900 tabular-nums">
                    {turmaAlerts.length}
                  </p>
                  <p className="mt-1 text-[11px] sm:text-xs text-slate-400">
                    entraram, pendentes na sala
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
              <div className="flex items-start sm:items-center gap-2 font-bold text-amber-950">
                <AlertCircle className="h-4 w-4 text-amber-600 shrink-0 mt-0.5 sm:mt-0" />
                <span>
                  {turmaAlerts.length} aluno(s) do {activeTurma} entraram pela portaria hoje, mas ainda não passaram o cartão na sala:
                </span>
              </div>
              <div className="flex flex-col sm:flex-row sm:flex-wrap gap-2">
                {turmaAlerts.map((al) => (
                  <div
                    key={al.student_id}
                    className="flex items-center justify-between sm:inline-flex gap-2 rounded-xl bg-white border border-amber-200 px-3 py-2 sm:py-1.5 text-slate-800 shadow-2xs"
                  >
                    <div className="min-w-0">
                      <strong className="font-semibold block sm:inline truncate">
                        {al.full_name}
                      </strong>
                      <span className="text-slate-400 font-mono sm:ml-1.5 block sm:inline text-[11px]">
                        portaria {formatTimeBR(al.gate_entered_at).slice(0, 5)}
                      </span>
                    </div>
                    <button
                      onClick={() =>
                        handleQuickManualPresence(
                          al.student_id,
                          al.grade_class,
                          'Confirmado em sala pelo professor (entrou na portaria sem leitura USB)'
                        )
                      }
                      className="shrink-0 rounded-lg bg-emerald-50 hover:bg-emerald-100 border border-emerald-200 px-2.5 py-1.5 sm:py-0.5 text-[11px] font-bold text-emerald-800 transition-colors touch-manipulation"
                    >
                      Confirmar em sala
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Leituras Registradas vs Lista Nominal Completa */}
          <section className="bg-white rounded-2xl border border-slate-200 shadow-2xs overflow-hidden">
            <div className="p-3.5 sm:px-5 sm:py-4 border-b border-slate-100 flex flex-col sm:flex-row sm:items-center justify-between gap-2.5 sm:gap-3">
              <div className="grid grid-cols-2 sm:inline-flex rounded-xl bg-slate-100 p-1 gap-1 w-full sm:w-auto">
                <button
                  onClick={() => setChamadaSubView('leituras')}
                  className={`rounded-lg px-2.5 sm:px-4 py-2 sm:py-1.5 text-xs font-bold transition-all text-center truncate ${
                    chamadaSubView === 'leituras'
                      ? 'bg-white text-slate-900 shadow-2xs'
                      : 'text-slate-600 hover:text-slate-900'
                  }`}
                >
                  Leituras ({turmaPresencas.length})
                </button>
                <button
                  onClick={() => setChamadaSubView('nominal')}
                  className={`rounded-lg px-2.5 sm:px-4 py-2 sm:py-1.5 text-xs font-bold transition-all text-center truncate ${
                    chamadaSubView === 'nominal'
                      ? 'bg-white text-slate-900 shadow-2xs'
                      : 'text-slate-600 hover:text-slate-900'
                  }`}
                >
                  Lista Nominal ({turmaStudents.length})
                </button>
              </div>

              <span className="text-xs text-slate-500">
                Registros exclusivos de <strong>{activeTurma}</strong>
              </span>
            </div>

            {chamadaSubView === 'leituras' ? (
              turmaPresencas.length === 0 ? (
                <div className="py-14 px-4 text-center text-sm text-slate-400">
                  Nenhuma leitura registrada para <strong>{activeTurma}</strong> hoje.
                </div>
              ) : (
                <>
                  {/* MOBILE (< md): Cards de Leitura */}
                  <div className="md:hidden divide-y divide-slate-100">
                    {turmaPresencas.map((p) => {
                      const stCfg = STATUS_BADGE[p.status] || STATUS_BADGE.PRESENT;
                      const sgCfg =
                        SIGA_BADGE[p.siga_sync_status] || SIGA_BADGE.SKIPPED;
                      return (
                        <div key={p.id} className="p-4 space-y-2">
                          <div className="flex items-start justify-between gap-2">
                            <div className="min-w-0">
                              <p className="text-sm font-bold text-slate-900">
                                {p.student_name || 'Cartão não vinculado'}
                              </p>
                              <p className="text-xs text-slate-500 mt-0.5">
                                <span className="font-mono">{formatTimeBR(p.occurred_at)}</span> •{' '}
                                {p.enrollment_code || p.card_uid}
                              </p>
                            </div>
                            <span
                              className={`shrink-0 inline-flex rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${stCfg.cls}`}
                            >
                              {stCfg.label}
                            </span>
                          </div>

                          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600 pt-0.5">
                            <span>
                              {p.disciplina ? (
                                <>
                                  <strong className="text-slate-800">{p.disciplina}</strong>{' '}
                                  <span className="text-slate-400">({p.horario_aula})</span>
                                </>
                              ) : (
                                <span className="text-slate-400">Fora da grade</span>
                              )}{' '}
                              • {p.sala_nome}
                            </span>

                            <div className="flex items-center gap-2">
                              {!isSalaRole && (
                                <span
                                  className={`inline-flex rounded-full border px-2 py-0.5 text-[11px] font-semibold ${sgCfg.cls}`}
                                >
                                  {sgCfg.label}
                                </span>
                              )}
                              <button
                                type="button"
                                onClick={() => setUndoTarget(p)}
                                className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white hover:bg-rose-50 hover:border-rose-200 hover:text-rose-700 active:bg-rose-100 px-2.5 py-1 text-[11px] font-bold text-slate-600 transition-colors touch-manipulation"
                              >
                                <Undo2 className="h-3 w-3" />
                                <span>Desfazer</span>
                              </button>
                            </div>
                          </div>

                          {p.observacao && (
                            <p className="rounded-lg bg-slate-50 border border-slate-200/70 px-2.5 py-1.5 text-xs text-slate-600">
                              {p.observacao}
                            </p>
                          )}
                        </div>
                      );
                    })}
                  </div>

                  {/* DESKTOP (md+): Tabela */}
                  <div className="hidden md:block overflow-x-auto">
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
                          <th className="py-3 px-5 text-right">Ações</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100 text-sm">
                        {turmaPresencas.map((p) => {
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
                              <td className="py-3.5 px-5 whitespace-nowrap text-right">
                                <button
                                  type="button"
                                  onClick={() => setUndoTarget(p)}
                                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white hover:bg-rose-50 hover:border-rose-200 hover:text-rose-700 px-2.5 py-1 text-xs font-semibold text-slate-600 transition-colors"
                                  title="Desfazer este registro de chamada"
                                >
                                  <Undo2 className="h-3.5 w-3.5" />
                                  <span>Desfazer</span>
                                </button>
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </>
              )
            ) : turmaStudents.length === 0 ? (
              <div className="py-14 px-4 text-center text-sm text-slate-400">
                Nenhum aluno ativo cadastrado na turma {activeTurma}.
              </div>
            ) : (
              <>
                {/* MOBILE (< md): Lista Nominal em Cards */}
                <div className="md:hidden divide-y divide-slate-100">
                  {turmaStudents.map((st) => {
                    const isPresent = turmaValidStudentIds.has(st.id);
                    const inGateAlert = turmaAlerts.some(
                      (a) => a.student_id === st.id
                    );
                    return (
                      <div
                        key={st.id}
                        className="p-4 flex items-center justify-between gap-3"
                      >
                        <div className="min-w-0 space-y-1">
                          <p className="text-sm font-bold text-slate-900 truncate">
                            {st.full_name}
                          </p>
                          <p className="text-xs font-mono text-slate-500">
                            {st.enrollment_code} • {st.card_uid || 'Sem cartão'}
                          </p>
                          <div>
                            {isPresent ? (
                              <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 border border-emerald-200 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-800">
                                <CheckCircle2 className="h-3 w-3" />
                                Presente em sala
                              </span>
                            ) : inGateAlert ? (
                              <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 border border-amber-200 px-2.5 py-0.5 text-[11px] font-semibold text-amber-800">
                                <AlertCircle className="h-3 w-3" />
                                Na escola (sem leitura)
                              </span>
                            ) : (
                              <span className="inline-flex rounded-full bg-slate-100 border border-slate-200 px-2.5 py-0.5 text-[11px] font-medium text-slate-500">
                                Sem registro hoje
                              </span>
                            )}
                          </div>
                        </div>

                        {!isPresent ? (
                          <button
                            onClick={() =>
                              handleQuickManualPresence(
                                st.id,
                                st.grade_class,
                                'Lançamento nominal direto na lista da turma'
                              )
                            }
                            className="shrink-0 min-h-[38px] rounded-xl border border-emerald-200 bg-emerald-50/70 active:bg-emerald-100 px-3 py-1.5 text-xs font-bold text-emerald-900 transition-colors touch-manipulation"
                          >
                            Marcar Presença
                          </button>
                        ) : (
                          (() => {
                            const latestP = turmaLatestValidPresenceByStudent.get(st.id);
                            if (!latestP) return null;
                            return (
                              <button
                                type="button"
                                onClick={() => setUndoTarget(latestP)}
                                className="shrink-0 min-h-[38px] inline-flex items-center gap-1 rounded-xl border border-slate-200 bg-white active:bg-rose-50 px-3 py-1.5 text-xs font-bold text-slate-600 transition-colors touch-manipulation"
                              >
                                <Undo2 className="h-3.5 w-3.5" />
                                <span>Desfazer</span>
                              </button>
                            );
                          })()
                        )}
                      </div>
                    );
                  })}
                </div>

                {/* DESKTOP (md+): Tabela Nominal */}
                <div className="hidden md:block overflow-x-auto">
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
                      {turmaStudents.map((st) => {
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
                              {!isPresent ? (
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
                              ) : (
                                (() => {
                                  const latestP = turmaLatestValidPresenceByStudent.get(st.id);
                                  if (!latestP) return null;
                                  return (
                                    <button
                                      type="button"
                                      onClick={() => setUndoTarget(latestP)}
                                      className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white hover:bg-rose-50 hover:border-rose-200 hover:text-rose-700 px-3 py-1 text-xs font-semibold text-slate-600 transition-colors"
                                    >
                                      <Undo2 className="h-3.5 w-3.5" />
                                      <span>Desfazer</span>
                                    </button>
                                  );
                                })()
                              )}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </>
            )}
          </section>
        </>
      )}

      {/* ========================================================================
          VISÃO 2: GRADE HORÁRIA (/salas/grade) — CALENDÁRIO SEMANAL & BLOCOS
      ======================================================================== */}
      {mode === 'grade' && (
        <>
          <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3.5 sm:gap-4">
            <div>
              <p className="text-xs font-semibold uppercase tracking-wider text-emerald-700">
                Planejamento Pedagógico • {allGrades.length} horários ativos na escola
              </p>
              <h1 className="text-xl sm:text-2xl font-bold tracking-tight text-slate-900 mt-1">
                Grade Horária — Calendário Semanal
              </h1>
            </div>

            <div className="flex flex-col sm:flex-row sm:flex-wrap items-stretch sm:items-center gap-2.5">
              {/* Alternador Calendário Semanal vs Blocos por Turma */}
              <div className="grid grid-cols-2 sm:inline-flex rounded-xl bg-white border border-slate-200 p-1 gap-1">
                <button
                  onClick={() => setGradeViewMode('calendario')}
                  className={`inline-flex items-center justify-center gap-1.5 rounded-lg px-3.5 py-2 sm:py-1.5 text-xs font-bold transition-all ${
                    gradeViewMode === 'calendario'
                      ? 'bg-emerald-700 text-white'
                      : 'text-slate-600 hover:text-slate-900'
                  }`}
                >
                  <CalendarDays className="h-3.5 w-3.5" />
                  Calendário
                </button>
                <button
                  onClick={() => setGradeViewMode('blocos')}
                  className={`inline-flex items-center justify-center gap-1.5 rounded-lg px-3.5 py-2 sm:py-1.5 text-xs font-bold transition-all ${
                    gradeViewMode === 'blocos'
                      ? 'bg-emerald-700 text-white'
                      : 'text-slate-600 hover:text-slate-900'
                  }`}
                >
                  <LayoutGrid className="h-3.5 w-3.5" />
                  Por Turma
                </button>
              </div>

              {!isSalaRole && salas.length === 0 && (
                <button
                  onClick={handleSeed14Salas}
                  className="min-h-[42px] sm:min-h-0 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                >
                  Inicializar 14 Salas Padrão
                </button>
              )}

              {!isSalaRole && (
                <button
                  onClick={() =>
                    openNewGradeModal({
                      turma: gradeTurma,
                      dia: mobileGradeDay,
                    })
                  }
                  disabled={salas.length === 0}
                  className="min-h-[42px] sm:min-h-0 inline-flex items-center justify-center gap-1.5 rounded-xl sm:rounded-lg bg-emerald-700 px-4 py-2 text-xs font-bold text-white hover:bg-emerald-800 disabled:opacity-40 transition-colors touch-manipulation"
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
              <div className="bg-white rounded-2xl border border-slate-200 p-4 grid grid-cols-1 md:grid-cols-12 gap-3.5 sm:gap-4 items-end shadow-2xs">
                <div className="md:col-span-5 space-y-1">
                  <label className="block text-xs font-semibold text-slate-700">
                    {gradeSalaFilter
                      ? 'Exibindo todas as turmas na sala especial selecionada'
                      : 'Turma em exibição no calendário'}
                  </label>
                  <CustomSelect
                    value={gradeTurma}
                    disabled={Boolean(gradeSalaFilter)}
                    onChange={(val) => {
                      setGradeTurma(val);
                    }}
                    searchable
                    searchPlaceholder="Buscar turma..."
                    options={turmaOptions}
                  />
                </div>

                <div className="md:col-span-5 space-y-1.5">
                  <label className="inline-flex items-center gap-1.5 text-xs font-bold text-slate-700">
                    <MapPin className="h-3.5 w-3.5 text-[#14532D]" />
                    Filtrar por Sala Especial
                  </label>
                  <div className="flex flex-wrap gap-1.5">
                    {[
                      { code: '', label: 'Sala da turma' },
                      { code: 'gomaker', label: 'GoMaker' },
                      { code: 'sala-informatica', label: 'Informática' },
                      { code: 'sala-artes', label: 'Artes' },
                    ].map((opt) => {
                      const active = gradeSalaFilter === opt.code;
                      return (
                        <button
                          key={opt.code || 'all'}
                          type="button"
                          onClick={() => setGradeSalaFilter(opt.code)}
                          className={`min-h-[38px] rounded-xl px-3 py-1.5 text-xs font-bold transition-all touch-manipulation ${
                            active
                              ? 'bg-[#14532D] text-white shadow-xs'
                              : 'bg-slate-100 text-slate-700 hover:bg-slate-200/80'
                          }`}
                        >
                          {opt.label}
                        </button>
                      );
                    })}
                  </div>
                </div>

                <div className="md:col-span-2 flex items-center justify-between md:justify-end gap-3 pb-0.5 text-xs text-slate-500">
                  <span>
                    <strong className="text-slate-900">{calendarData.totalClasses}</strong>{' '}
                    aulas/semana{' '}
                    <strong>
                      {gradeSalaFilter
                        ? SPECIAL_SHARED_ROOMS.find((r) => r.codigo === gradeSalaFilter)
                            ?.filterLabel || ''
                        : `em ${gradeTurma}`}
                    </strong>
                  </span>
                </div>
              </div>

              {/* =============================================================
                  MOBILE & TABLET (< lg): SELETOR DE DIA + LINHA DO TEMPO VERTICAL
              ============================================================= */}
              <div className="lg:hidden space-y-3">
                {/* Seletor Seg | Ter | Qua | Qui | Sex */}
                <div className="grid grid-cols-5 gap-1.5 bg-white rounded-2xl border border-slate-200 p-1.5 shadow-2xs">
                  {CALENDAR_DAYS.map((day) => {
                    const isSelected = mobileGradeDay === day.value;
                    const isToday = day.value === todayWeekday;
                    return (
                      <button
                        key={day.value}
                        type="button"
                        onClick={() => setMobileGradeDay(day.value)}
                        className={`relative rounded-xl py-2.5 px-1 text-center transition-all touch-manipulation ${
                          isSelected
                            ? 'bg-emerald-700 text-white shadow-xs'
                            : isToday
                            ? 'bg-emerald-50 text-emerald-900 font-bold'
                            : 'text-slate-600 hover:bg-slate-50'
                        }`}
                      >
                        <span className="block text-xs font-bold">{day.short}</span>
                        {isToday && (
                          <span
                            className={`mt-0.5 block text-[9px] font-extrabold uppercase ${
                              isSelected ? 'text-emerald-100' : 'text-emerald-700'
                            }`}
                          >
                            Hoje
                          </span>
                        )}
                      </button>
                    );
                  })}
                </div>

                {/* Lista Vertical de Horários do Dia Selecionado */}
                <div className="bg-white rounded-2xl border border-slate-200 divide-y divide-slate-100 overflow-hidden shadow-2xs">
                  {calendarData.slots.map((slot, idx) => {
                    const slotKey = `${slot.inicio}-${slot.fim}`;
                    const items =
                      calendarData.cellLookup.get(
                        `${mobileGradeDay}|${slotKey}`
                      ) || [];

                    return (
                      <div key={slotKey} className="p-3.5 sm:p-4 flex gap-3.5 items-stretch">
                        <div className="w-20 shrink-0 flex flex-col justify-center border-r border-slate-100 pr-3">
                          <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                            {idx + 1}º Hor.
                          </span>
                          <span className="font-mono text-xs font-bold text-slate-800 mt-0.5">
                            {slot.inicio}
                          </span>
                          <span className="font-mono text-[11px] text-slate-400">
                            às {slot.fim}
                          </span>
                        </div>

                        <div className="flex-1 min-w-0">
                          {items.length === 0 ? (
                            isSalaRole ? (
                              <div className="h-full min-h-[56px] rounded-xl bg-slate-50/80 border border-slate-100 flex items-center justify-center text-xs font-medium text-slate-400">
                                Horário sem aula
                              </div>
                            ) : (
                              <button
                                type="button"
                                onClick={() =>
                                  openNewGradeModal({
                                    turma: gradeTurma,
                                    dia: mobileGradeDay,
                                    inicio: slot.inicio,
                                    fim: slot.fim,
                                  })
                                }
                                className="w-full h-full min-h-[60px] rounded-xl border border-dashed border-slate-200 active:border-emerald-500 active:bg-emerald-50/50 flex items-center justify-center gap-1.5 text-xs font-semibold text-slate-400 active:text-emerald-700 transition-colors touch-manipulation"
                              >
                                <Plus className="h-4 w-4" />
                                <span>Sem aula • Adicionar</span>
                              </button>
                            )
                          ) : (
                            <div className="space-y-2">
                              {items.map((g) => {
                                const pal = getDisciplinePalette(g.disciplina);
                                return (
                                  <div
                                    key={g.id}
                                    className={`rounded-xl border p-3 ${pal.bg} ${pal.border}`}
                                  >
                                    <div className="flex items-start justify-between gap-2">
                                      <div className="min-w-0">
                                        <p
                                          className={`text-sm font-bold leading-snug ${pal.title}`}
                                        >
                                          {g.disciplina}
                                        </p>
                                        {g.professor_nome && (
                                          <p className="mt-0.5 text-xs text-slate-600 truncate">
                                            {g.professor_nome}
                                          </p>
                                        )}
                                      </div>

                                      {!isSalaRole && (
                                        <button
                                          type="button"
                                          onClick={() => handleDeleteGrade(g.id)}
                                          aria-label="Remover horário"
                                          className="p-1.5 rounded-lg bg-white/80 border border-slate-200/70 text-slate-500 active:text-rose-600 shrink-0 touch-manipulation"
                                        >
                                          <Trash2 className="h-3.5 w-3.5" />
                                        </button>
                                      )}
                                    </div>

                                    <div className="mt-2 flex flex-wrap items-center gap-1.5">
                                      <span
                                        className={`inline-block rounded-md px-2 py-0.5 text-[11px] font-semibold ${pal.pill}`}
                                      >
                                        {gradeSalaFilter
                                          ? g.turma
                                          : SPECIAL_SHARED_ROOMS.find((sp) =>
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
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>

              {/* =============================================================
                  DESKTOP (lg+): MATRIZ SEMANAL COMPLETA (SEG A SEX)
              ============================================================= */}
              <div className="hidden lg:block bg-white rounded-2xl border border-slate-200 shadow-2xs overflow-hidden">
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
                            <td className="py-4 px-4 bg-slate-50/70 align-middle whitespace-nowrap">
                              <span className="block text-[11px] font-bold uppercase tracking-wider text-slate-400">
                                {idx + 1}º Horário
                              </span>
                              <span className="mt-0.5 block font-mono text-xs sm:text-sm font-bold text-slate-800">
                                {slot.inicio} – {slot.fim}
                              </span>
                            </td>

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
                                                {gradeSalaFilter
                                                  ? g.turma
                                                  : SPECIAL_SHARED_ROOMS.find((sp) =>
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
            /* VISÃO EM BLOCOS POR TURMA */
            <div className="space-y-6">
              {SCHOOL_STAGES.map((stage) => (
                <div key={stage.id} className="space-y-3">
                  <h2 className="text-xs font-bold uppercase tracking-wider text-slate-600 border-b border-slate-200 pb-1.5">
                    {stage.label}
                  </h2>

                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5 sm:gap-4">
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
                          className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 flex flex-col justify-between hover:border-emerald-400 hover:shadow-sm transition-all"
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
                              setGradeViewMode('calendario');
                            }}
                            className="mt-4 w-full min-h-[40px] sm:min-h-0 rounded-xl bg-slate-100 hover:bg-emerald-700 hover:text-white active:bg-emerald-800 active:text-white py-2 text-xs font-bold text-slate-800 transition-colors touch-manipulation"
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
          VISÃO 3: CONTROLE DA DIREÇÃO (/salas/direcao)
      ======================================================================== */}
      {mode === 'direcao' && (
        <>
          <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3.5 sm:gap-4">
            <div>
              <p className="text-xs font-semibold uppercase tracking-wider text-emerald-700">
                Visão Executiva da Escola •{' '}
                {summary ? formatDateOnlyBR(summary.school_date) : 'Hoje'}
              </p>
              <h1 className="text-xl sm:text-2xl font-bold tracking-tight text-slate-900 mt-1">
                Controle da Direção & Coordenação
              </h1>
            </div>

            <div className="grid grid-cols-2 sm:flex sm:flex-wrap items-center gap-2 sm:gap-2.5">
              <input
                type="date"
                value={direcaoDate}
                onChange={(e) => setDirecaoDate(e.target.value)}
                title="Filtrar dia para contingência e reenvio SIGA"
                className="col-span-2 sm:col-span-1 w-full sm:w-auto min-h-[44px] sm:min-h-0 rounded-xl border border-slate-200 bg-white px-3 py-2 text-base sm:text-xs font-semibold text-slate-700 focus:outline-none focus:ring-2 focus:ring-emerald-600/20"
              />

              <CustomSelect
                className="col-span-2 sm:col-span-1 w-full sm:w-48"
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
                className="min-h-[42px] sm:min-h-0 inline-flex items-center justify-center gap-1.5 rounded-xl border border-amber-300 bg-amber-50 px-3 py-2 text-xs font-bold text-amber-900 hover:bg-amber-100 disabled:opacity-50 touch-manipulation"
              >
                <Download className="h-3.5 w-3.5 shrink-0" />
                <span className="truncate">Contingência SIGA</span>
              </button>

              <button
                onClick={handleBatchRetrySiga}
                disabled={batchRetrying}
                className="min-h-[42px] sm:min-h-0 inline-flex items-center justify-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50 touch-manipulation"
              >
                <RotateCw
                  className={`h-3.5 w-3.5 text-emerald-700 shrink-0 ${
                    batchRetrying ? 'animate-spin' : ''
                  }`}
                />
                <span className="truncate">Reenfileirar SIGA</span>
              </button>

              <button
                onClick={loadAll}
                className="col-span-2 sm:col-span-1 min-h-[42px] sm:min-h-0 inline-flex items-center justify-center gap-1.5 rounded-xl bg-slate-900 px-4 py-2.5 text-xs font-semibold text-white hover:bg-slate-800 touch-manipulation"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                <span>Atualizar Painel</span>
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
              <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4">
                <div className="bg-white rounded-2xl border border-slate-200 border-l-4 border-l-emerald-600 p-4 sm:p-5">
                  <p className="text-xs font-semibold text-slate-500">
                    Presenças em Sala
                  </p>
                  <p className="mt-1.5 sm:mt-2 text-2xl sm:text-3xl font-bold text-slate-900 tabular-nums">
                    {validPres}
                  </p>
                  <p className="mt-1 text-[11px] sm:text-xs text-slate-500">
                    em {summary?.total_grades_hoje ?? 0} aulas hoje
                  </p>
                </div>

                <div className="bg-white rounded-2xl border border-slate-200 border-l-4 border-l-amber-500 p-4 sm:p-5">
                  <p className="text-xs font-semibold text-slate-500">
                    Portaria × Sala
                  </p>
                  <p className="mt-1.5 sm:mt-2 text-2xl sm:text-3xl font-bold text-slate-900 tabular-nums">
                    {missingAll}
                  </p>
                  <p className="mt-1 text-[11px] sm:text-xs text-slate-500">
                    {missingAll === 0
                      ? '100% em sala'
                      : 'sem leitura na sala'}
                  </p>
                </div>

                <div className="bg-white rounded-2xl border border-slate-200 border-l-4 border-l-sky-600 p-4 sm:p-5">
                  <p className="text-xs font-semibold text-slate-500">
                    Pontualidade
                  </p>
                  <div className="mt-1.5 sm:mt-2 flex items-baseline gap-1.5">
                    <p className="text-2xl sm:text-3xl font-bold text-slate-900 tabular-nums">
                      {punctualityRate}%
                    </p>
                    <span className="text-[11px] text-amber-700 font-semibold">
                      ({lateAll})
                    </span>
                  </div>
                  <p className="mt-1 text-[11px] sm:text-xs text-slate-500 truncate">
                    {topLateTurma && topLateTurma.lateCount > 0
                      ? `Atenção: ${topLateTurma.turma}`
                      : 'Sem concentração crítica'}
                  </p>
                </div>

                <div className="bg-white rounded-2xl border border-slate-200 border-l-4 border-l-indigo-600 p-4 sm:p-5">
                  <p className="text-xs font-semibold text-slate-500">
                    Salas & SIGA
                  </p>
                  <div className="mt-1.5 sm:mt-2 flex items-baseline gap-1.5">
                    <p className="text-2xl sm:text-3xl font-bold text-slate-900 tabular-nums">
                      {salasWithReads}/{salas.length || 14}
                    </p>
                  </div>
                  <p className="mt-1 text-[11px] sm:text-xs text-slate-500">
                    SIGA: {summary?.siga_sincronizados ?? 0} OK •{' '}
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

          {/* Central de Relatórios & Planilhas Formatadas (.XLSX e .PDF) */}
          <div className="bg-white rounded-2xl sm:rounded-xl border border-slate-300/90 shadow-xs overflow-hidden">
            <div className="bg-slate-50 border-b border-slate-200 px-4 sm:px-5 py-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
              <div className="flex items-start sm:items-center gap-2.5">
                <FileSpreadsheet className="h-4 w-4 text-[#14532D] shrink-0 mt-0.5 sm:mt-0" />
                <div>
                  <h2 className="text-sm font-bold text-slate-900">
                    Planilhas Formatadas (.XLSX) e Relatórios da Direção
                  </h2>
                  <p className="text-xs text-slate-500">
                    Arquivos com cabeçalho institucional e colunas ajustadas para o Excel.
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => navigate('/analytics')}
                className="inline-flex items-center gap-1 text-xs font-bold text-[#14532D] hover:text-emerald-900 self-start sm:self-auto"
              >
                <span>Dashboards e Power BI</span>
                <ArrowUpRight className="h-3.5 w-3.5" />
              </button>
            </div>

            <div className="p-4 sm:p-5 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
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
                className="group flex items-center justify-between gap-3 rounded-xl border border-slate-300/90 bg-white hover:border-[#14532D] active:bg-emerald-50/40 px-4 py-3.5 text-left shadow-2xs transition-all disabled:opacity-50 touch-manipulation"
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
                className="group flex items-center justify-between gap-3 rounded-xl border border-slate-300/90 bg-white hover:border-[#14532D] active:bg-emerald-50/40 px-4 py-3.5 text-left shadow-2xs transition-all disabled:opacity-50 touch-manipulation"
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
                disabled={downloadingReport === 'closing-pdf'}
                onClick={() =>
                  handleDownloadServerReport(
                    'closing-pdf',
                    `/api/v1/reports/closing-pdf${
                      direcaoDate ? `?target_date=${direcaoDate}` : ''
                    }`,
                    `fechamento_diario_turmas_ces_${direcaoDate || 'hoje'}.pdf`
                  )
                }
                className="group flex items-center justify-between gap-3 rounded-xl border border-slate-300/90 bg-white hover:border-[#14532D] active:bg-emerald-50/40 px-4 py-3.5 text-left shadow-2xs transition-all disabled:opacity-50 touch-manipulation"
              >
                <div className="flex items-center gap-3 min-w-0">
                  <FileText className="h-5 w-5 text-amber-700 shrink-0" />
                  <div className="min-w-0">
                    <span className="block text-xs font-bold text-slate-900 truncate">
                      Fechamento por Turma (18h)
                    </span>
                    <span className="block text-[11px] text-slate-500 truncate mt-0.5">
                      Faltas, atrasos e saídas (.pdf)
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
                className="group flex items-center justify-between gap-3 rounded-xl border border-slate-300/90 bg-white hover:border-[#14532D] active:bg-emerald-50/40 px-4 py-3.5 text-left shadow-2xs transition-all disabled:opacity-50 touch-manipulation"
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

          {/* Item 5: Alerta de Aulas já Encerradas Sem Nenhuma Chamada Registrada */}
          {summary &&
            (summary.classes_without_attendance?.length ?? 0) > 0 && (
              <div className="rounded-2xl bg-rose-50/90 border border-rose-200 p-4 sm:p-5 text-xs space-y-3">
                <div className="flex items-start sm:items-center gap-2 font-bold text-rose-950">
                  <AlertCircle className="h-4 w-4 text-rose-600 shrink-0 mt-0.5 sm:mt-0" />
                  <span>
                    Atenção Direção: {summary.classes_without_attendance!.length}{' '}
                    aula(s) já encerrada(s) hoje sem nenhuma leitura de chamada registrada:
                  </span>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
                  {summary.classes_without_attendance!.map((cl) => (
                    <div
                      key={cl.grade_horaria_id}
                      className="flex items-center justify-between gap-2 rounded-xl bg-white border border-rose-200 px-3 py-2 text-slate-800 shadow-2xs"
                    >
                      <div className="min-w-0">
                        <p className="font-bold text-slate-900 truncate">
                          {cl.turma} • {cl.disciplina}
                        </p>
                        <p className="text-[11px] text-slate-500 truncate">
                          {cl.hora_inicio}–{cl.hora_fim}
                          {cl.professor_nome ? ` • ${cl.professor_nome}` : ''}
                          {cl.students_at_gate > 0
                            ? ` • ${cl.students_at_gate} na escola`
                            : ''}
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() => {
                          handleSelectActiveTurma(cl.turma);
                          navigate('/salas');
                        }}
                        className="shrink-0 rounded-lg bg-rose-50 hover:bg-rose-100 border border-rose-200 px-2.5 py-1 text-[11px] font-bold text-rose-800 transition-colors"
                      >
                        Abrir turma
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            )}

          {/* Alerta Geral de Evasão Interna */}
          {summary && summary.missing_in_classroom_alerts.length > 0 && (
            <div className="rounded-2xl bg-amber-50/90 border border-amber-200 p-4 sm:p-5 text-xs space-y-3">
              <div className="flex items-start sm:items-center gap-2 font-bold text-amber-950">
                <AlertCircle className="h-4 w-4 text-amber-600 shrink-0 mt-0.5 sm:mt-0" />
                <span>
                  Alerta de Controle Interno: {summary.missing_in_classroom_alerts.length}{' '}
                  aluno(s) passaram pela Portaria hoje, mas ainda não registraram presença em sala:
                </span>
              </div>
              <div className="flex flex-col sm:flex-row sm:flex-wrap gap-2">
                {summary.missing_in_classroom_alerts.map((al) => (
                  <div
                    key={al.student_id}
                    className="flex items-center justify-between sm:inline-flex gap-2 rounded-xl bg-white border border-amber-200 px-3 py-2 sm:py-1.5 text-slate-800 shadow-2xs"
                  >
                    <div className="min-w-0">
                      <strong className="font-semibold block sm:inline truncate">
                        {al.full_name}
                      </strong>
                      <span className="inline-block rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold text-slate-600 sm:ml-1.5 mr-1.5 sm:mr-0 mt-0.5 sm:mt-0">
                        {al.grade_class}
                      </span>
                      <span className="text-slate-400 font-mono text-[11px] sm:ml-1.5">
                        portaria {formatTimeBR(al.gate_entered_at).slice(0, 5)}
                      </span>
                    </div>
                    <button
                      onClick={() =>
                        handleQuickManualPresence(
                          al.student_id,
                          al.grade_class,
                          'Regularizado pela Direção no painel de controle interno'
                        )
                      }
                      className="shrink-0 rounded-lg bg-emerald-50 hover:bg-emerald-100 border border-emerald-200 px-2.5 py-1.5 sm:py-0.5 text-[11px] font-bold text-emerald-800 transition-colors touch-manipulation"
                    >
                      Confirmar
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Painel Gerencial com 4 Sub-visões da Direção */}
          <section className="bg-white rounded-2xl border border-slate-200 shadow-2xs overflow-hidden">
            <div className="p-3.5 sm:px-5 sm:py-4 border-b border-slate-100 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div className="grid grid-cols-2 sm:inline-flex rounded-xl bg-slate-100 p-1 gap-1 w-full sm:w-auto">
                <button
                  onClick={() => setDirecaoTab('turmas')}
                  className={`rounded-lg px-2 sm:px-3.5 py-2 sm:py-1.5 text-xs font-bold transition-all text-center truncate ${
                    direcaoTab === 'turmas'
                      ? 'bg-white text-slate-900 shadow-2xs'
                      : 'text-slate-600 hover:text-slate-900'
                  }`}
                >
                  Turmas ({ALL_STANDARD_CLASSES.length})
                </button>
                <button
                  onClick={() => setDirecaoTab('professores')}
                  className={`rounded-lg px-2 sm:px-3.5 py-2 sm:py-1.5 text-xs font-bold transition-all text-center truncate ${
                    direcaoTab === 'professores'
                      ? 'bg-white text-slate-900 shadow-2xs'
                      : 'text-slate-600 hover:text-slate-900'
                  }`}
                >
                  Professores ({professoresList.length})
                </button>
                <button
                  onClick={() => setDirecaoTab('salas')}
                  className={`rounded-lg px-2 sm:px-3.5 py-2 sm:py-1.5 text-xs font-bold transition-all text-center truncate ${
                    direcaoTab === 'salas'
                      ? 'bg-white text-slate-900 shadow-2xs'
                      : 'text-slate-600 hover:text-slate-900'
                  }`}
                >
                  Salas ({salas.length})
                </button>
                <button
                  onClick={() => setDirecaoTab('siga')}
                  className={`rounded-lg px-2 sm:px-3.5 py-2 sm:py-1.5 text-xs font-bold transition-all text-center truncate ${
                    direcaoTab === 'siga'
                      ? 'bg-white text-slate-900 shadow-2xs'
                      : 'text-slate-600 hover:text-slate-900'
                  }`}
                >
                  SIGA ({sigaLogs.length})
                </button>
              </div>

              <div className="flex items-center gap-2 w-full sm:w-auto">
                {direcaoTab === 'salas' && (
                  <button
                    onClick={() => setShowSalaModal(true)}
                    className="w-full sm:w-auto min-h-[40px] sm:min-h-0 inline-flex items-center justify-center gap-1.5 rounded-xl border border-slate-200 px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                  >
                    <Plus className="h-3.5 w-3.5" />
                    Nova Sala
                  </button>
                )}

                {direcaoTab === 'siga' && (
                  <CustomSelect
                    className="w-full sm:w-56"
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
              <>
                {/* MOBILE (< md): Cards por Turma */}
                <div className="md:hidden divide-y divide-slate-100">
                  {classBreakdown.map((row) => (
                    <div key={row.turma} className="p-4 space-y-3">
                      <div className="flex items-center justify-between gap-2">
                        <div>
                          <h3 className="text-sm font-bold text-slate-900">
                            {row.turma}
                          </h3>
                          <p className="text-xs text-slate-500">{row.salaNome}</p>
                        </div>
                        <button
                          type="button"
                          onClick={() => {
                            handleSelectActiveTurma(row.turma);
                            navigate('/salas');
                          }}
                          className="min-h-[36px] rounded-xl border border-slate-200 bg-white active:bg-emerald-700 active:text-white px-3 py-1.5 text-xs font-bold text-slate-700 transition-colors touch-manipulation"
                        >
                          Abrir Chamada
                        </button>
                      </div>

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
                        <span className="font-mono text-xs font-bold text-slate-800">
                          {row.rate}%
                        </span>
                      </div>

                      <div className="grid grid-cols-4 gap-1.5 text-center text-[11px]">
                        <div className="rounded-lg bg-slate-50 py-1.5 px-1">
                          <span className="block text-slate-400">Matric.</span>
                          <strong className="font-mono text-slate-800">
                            {row.enrolledCount}
                          </strong>
                        </div>
                        <div className="rounded-lg bg-emerald-50/60 py-1.5 px-1">
                          <span className="block text-emerald-700">Pres.</span>
                          <strong className="font-mono text-emerald-800">
                            {row.presentCount}
                          </strong>
                        </div>
                        <div className="rounded-lg bg-amber-50/60 py-1.5 px-1">
                          <span className="block text-amber-700">Atrasos</span>
                          <strong className="font-mono text-amber-800">
                            {row.lateCount}
                          </strong>
                        </div>
                        <div className="rounded-lg bg-slate-50 py-1.5 px-1">
                          <span className="block text-slate-400">Alertas</span>
                          <strong
                            className={`font-mono ${
                              row.missingInRoom.length > 0
                                ? 'text-amber-700'
                                : 'text-slate-500'
                            }`}
                          >
                            {row.missingInRoom.length}
                          </strong>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>

                {/* DESKTOP (md+): Tabela */}
                <div className="hidden md:block overflow-x-auto">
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
              </>
            )}

            {/* ABA DIREÇÃO 1.5: PROFESSORES TITULARES POR TURMA E DISCIPLINA (Item 11) */}
            {direcaoTab === 'professores' && (
              <div className="p-4 sm:p-5 space-y-4">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs text-slate-600 bg-slate-50 border border-slate-200/80 rounded-xl px-4 py-3">
                  <span>
                    Associe ou altere o(a) <strong>professor(a) titular</strong> de cada disciplina por turma. Quando houver substituição na sala, o sistema registrará automaticamente na observação quem era o titular ausente e quem assumiu a aula.
                  </span>
                </div>

                {(() => {
                  const filteredProfs = direcaoTurma
                    ? professoresList.filter((p) => p.turma === direcaoTurma)
                    : professoresList;

                  if (filteredProfs.length === 0) {
                    return (
                      <p className="py-10 text-center text-sm text-slate-400">
                        Nenhuma disciplina cadastrada na grade para o filtro atual.
                      </p>
                    );
                  }

                  return (
                    <div className="divide-y divide-slate-100 border border-slate-200 rounded-xl overflow-hidden">
                      {filteredProfs.map((item) => {
                        const pKey = `${item.turma}|${item.disciplina}`;
                        const draftVal =
                          profDrafts[pKey] !== undefined
                            ? profDrafts[pKey]
                            : item.professor_nome || '';
                        return (
                          <div
                            key={pKey}
                            className="p-3.5 sm:px-4 sm:py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2.5 bg-white hover:bg-slate-50/70"
                          >
                            <div className="min-w-0">
                              <span className="inline-block rounded-md bg-emerald-50 border border-emerald-200 px-2 py-0.5 text-[11px] font-bold text-emerald-900 mr-2">
                                {item.turma}
                              </span>
                              <strong className="text-sm font-bold text-slate-900">
                                {item.disciplina}
                              </strong>
                              <span className="text-xs text-slate-400 ml-2">
                                ({item.aulas_semana} aula(s)/sem)
                              </span>
                            </div>

                            <div className="flex items-center gap-2 w-full sm:w-96">
                              <input
                                type="text"
                                value={draftVal}
                                onChange={(e) =>
                                  setProfDrafts((prev) => ({
                                    ...prev,
                                    [pKey]: e.target.value,
                                  }))
                                }
                                placeholder="Nome do(a) professor(a) titular..."
                                className="flex-1 min-h-[40px] sm:min-h-[34px] rounded-xl border border-slate-200 px-3 py-1.5 text-base sm:text-xs text-slate-800 focus:outline-none focus:border-emerald-600"
                              />
                              <button
                                type="button"
                                disabled={savingProfKey === pKey}
                                onClick={() =>
                                  handleSaveProfessorTitular(
                                    item.turma,
                                    item.disciplina,
                                    draftVal
                                  )
                                }
                                className="min-h-[40px] sm:min-h-[34px] rounded-xl bg-emerald-700 hover:bg-emerald-800 px-3.5 py-1.5 text-xs font-bold text-white shrink-0 disabled:opacity-50 touch-manipulation"
                              >
                                {savingProfKey === pKey ? 'Salvando...' : 'Salvar'}
                              </button>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  );
                })()}
              </div>
            )}

            {/* ABA DIREÇÃO 2: MAPA DAS 14 SALAS USB */}
            {direcaoTab === 'salas' && (
              <div className="p-4 sm:p-5 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-3.5 sm:gap-4">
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
              <>
                {(() => {
                  const filteredLogs = sigaStatusFilter
                    ? sigaLogs.filter((l) => l.status === sigaStatusFilter)
                    : sigaLogs;

                  if (filteredLogs.length === 0) {
                    return (
                      <div className="py-14 px-4 text-center text-sm text-slate-400">
                        Nenhum registro encontrado na fila SIGA para este filtro.
                      </div>
                    );
                  }

                  return (
                    <>
                      {/* MOBILE (< md): Cards de Auditoria SIGA */}
                      <div className="md:hidden divide-y divide-slate-100">
                        {filteredLogs.map((log) => {
                          const cfg = SIGA_BADGE[log.status] || SIGA_BADGE.PENDING;
                          return (
                            <div key={log.id} className="p-4 space-y-2.5">
                              <div className="flex items-start justify-between gap-2">
                                <div className="min-w-0">
                                  <p className="text-sm font-bold text-slate-900">
                                    {log.student_name}
                                  </p>
                                  <p className="text-xs text-slate-500 mt-0.5">
                                    {log.turma} • <strong>{log.disciplina}</strong>
                                  </p>
                                </div>
                                <span
                                  className={`shrink-0 inline-flex rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${cfg.cls}`}
                                >
                                  {cfg.label} ({log.attempts}x)
                                </span>
                              </div>

                              <p className="text-xs text-slate-500 break-words">
                                {log.http_status ? `HTTP ${log.http_status} — ` : ''}
                                {log.error_message ||
                                  log.response_summary ||
                                  'Aguardando worker'}
                              </p>

                              <div className="flex items-center justify-between gap-2 pt-0.5">
                                <span className="text-[11px] text-slate-400">
                                  {formatDateTimeBR(log.created_at)}
                                </span>

                                {log.status !== 'SUCCESS' && (
                                  <button
                                    disabled={retryingLogId === log.id}
                                    onClick={() => handleRetrySiga(log.id)}
                                    className="min-h-[34px] inline-flex items-center gap-1.5 rounded-xl border border-slate-200 px-3 py-1 text-xs font-semibold text-slate-700 active:bg-slate-50 disabled:opacity-40 touch-manipulation"
                                  >
                                    <RotateCw
                                      className={`h-3 w-3 ${
                                        retryingLogId === log.id ? 'animate-spin' : ''
                                      }`}
                                    />
                                    Reenviar
                                  </button>
                                )}
                              </div>
                            </div>
                          );
                        })}
                      </div>

                      {/* DESKTOP (md+): Tabela SIGA */}
                      <div className="hidden md:block overflow-x-auto">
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
                            {filteredLogs.map((log) => {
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
                                            retryingLogId === log.id
                                              ? 'animate-spin'
                                              : ''
                                          }`}
                                        />
                                        Reenviar
                                      </button>
                                    )}
                                  </td>
                                </tr>
                              );
                            })}
                          </tbody>
                        </table>
                      </div>
                    </>
                  );
                })()}
              </>
            )}
          </section>
        </>
      )}

      {/* ========================================================================
          MODAL: NOVA AULA NA GRADE HORÁRIA (Bottom Sheet no mobile)
      ======================================================================== */}
      {showGradeModal && (
        <div className="fixed inset-0 z-50 bg-slate-900/45 backdrop-blur-xs flex items-end sm:items-center justify-center p-0 sm:p-4">
          <div className="bg-white rounded-t-3xl sm:rounded-2xl max-w-lg w-full p-5 sm:p-6 pb-safe shadow-2xl border border-slate-200 max-h-[92dvh] overflow-y-auto">
            <div className="w-10 h-1 rounded-full bg-slate-200 mx-auto mb-3 sm:hidden" />
            <div className="flex items-center justify-between">
              <h3 className="text-base font-bold text-slate-900">
                Adicionar Aula na Grade Horária
              </h3>
              <button
                onClick={() => setShowGradeModal(false)}
                className="p-2 -mr-1 rounded-xl text-slate-400 hover:text-slate-700"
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
                    onChange={(val) => {
                      setGrDisc(val);
                      const autoSp = autoSpaceCodeForDiscipline(val);
                      if (autoSp) {
                        const existingSp = salas.find((s) =>
                          matchesSpecialRoomFilter(autoSp, s.codigo, s.nome)
                        );
                        setGrSalaId(
                          existingSp ? String(existingSp.id) : `special:${autoSp}`
                        );
                      } else {
                        const foundRegular = salas.find(
                          (s) => s.turma_padrao === grTurma
                        );
                        if (foundRegular) setGrSalaId(String(foundRegular.id));
                      }
                      const assocProf = professoresList.find(
                        (p) =>
                          p.turma === grTurma &&
                          p.disciplina.toLowerCase() === val.toLowerCase()
                      );
                      if (assocProf?.professor_nome) {
                        setGrProf(assocProf.professor_nome);
                      }
                    }}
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
                    className="w-full min-h-[42px] sm:min-h-0 rounded-xl border border-slate-200 px-3.5 py-2 text-base sm:text-xs font-medium focus:outline-none focus:ring-2 focus:ring-emerald-600/20"
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
                <div className="col-span-2 sm:col-span-1">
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
                    className="w-full min-h-[42px] sm:min-h-0 rounded-xl border border-slate-200 px-3 py-2 text-base sm:text-xs font-semibold"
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
                    className="w-full min-h-[42px] sm:min-h-0 rounded-xl border border-slate-200 px-3 py-2 text-base sm:text-xs font-semibold"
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
                  className="w-full min-h-[42px] sm:min-h-0 rounded-xl border border-slate-200 px-3.5 py-2 text-base sm:text-xs font-mono"
                />
              </div>

              <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2 pt-3 pb-2 sm:pb-0">
                <button
                  type="button"
                  onClick={() => setShowGradeModal(false)}
                  className="min-h-[44px] sm:min-h-0 rounded-xl border border-slate-200 sm:border-0 px-4 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-100"
                >
                  Cancelar
                </button>
                <button
                  type="submit"
                  className="min-h-[44px] sm:min-h-0 rounded-xl bg-emerald-700 px-4 py-2 text-xs font-bold text-white hover:bg-emerald-800"
                >
                  Salvar no Calendário
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* ========================================================================
          MODAL: PRESENÇA MANUAL EM SALA (Bottom Sheet no mobile)
      ======================================================================== */}
      {showManualModal && (
        <div className="fixed inset-0 z-50 bg-slate-900/45 backdrop-blur-xs flex items-end sm:items-center justify-center p-0 sm:p-4">
          <div className="bg-white rounded-t-3xl sm:rounded-2xl max-w-md w-full p-5 sm:p-6 pb-safe shadow-2xl border border-slate-200 max-h-[90dvh] overflow-y-auto">
            <div className="w-10 h-1 rounded-full bg-slate-200 mx-auto mb-3 sm:hidden" />
            <div className="flex items-center justify-between">
              <h3 className="text-base font-bold text-slate-900">
                Presença Manual — {activeTurma}
              </h3>
              <button
                onClick={() => setShowManualModal(false)}
                className="p-2 -mr-1 rounded-xl text-slate-400 hover:text-slate-700"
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
                  Disciplina da Aula {!currentSlot && <span className="text-amber-700">(Obrigatória fora do horário)</span>}
                </label>
                <CustomSelect
                  value={manualDisciplina}
                  onChange={setManualDisciplina}
                  searchable
                  searchPlaceholder="Buscar disciplina..."
                  placeholder="Selecione a disciplina..."
                  options={
                    currentSlot
                      ? [
                          {
                            value: currentSlot.disciplina,
                            label: `Pela grade atual: ${currentSlot.disciplina}`,
                          },
                          ...allDisciplineOptions.filter(
                            (o) => o.value !== currentSlot.disciplina
                          ),
                        ]
                      : allDisciplineOptions
                  }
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
                  className="w-full min-h-[42px] sm:min-h-0 rounded-xl border border-slate-200 px-3.5 py-2 text-base sm:text-xs"
                />
              </div>
              <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2 pt-2 pb-2 sm:pb-0">
                <button
                  type="button"
                  onClick={() => setShowManualModal(false)}
                  className="min-h-[44px] sm:min-h-0 rounded-xl border border-slate-200 sm:border-0 px-4 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-100"
                >
                  Cancelar
                </button>
                <button
                  type="submit"
                  disabled={!manualStudentId || (!currentSlot && !manualDisciplina.trim())}
                  className="min-h-[44px] sm:min-h-0 rounded-xl bg-emerald-700 px-4 py-2 text-xs font-bold text-white hover:bg-emerald-800 disabled:opacity-40"
                >
                  Confirmar Presença
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* ========================================================================
          MODAL: DUPLA CONFIRMAÇÃO PARA DESFAZER PRESENÇA EM SALA
      ======================================================================== */}
      {undoTarget && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-xs flex items-end sm:items-center justify-center p-0 sm:p-4">
          <div className="bg-white rounded-t-3xl sm:rounded-2xl max-w-md w-full p-5 sm:p-6 pb-safe shadow-2xl border border-slate-200">
            <div className="w-10 h-1 rounded-full bg-slate-200 mx-auto mb-3 sm:hidden" />
            <div className="flex items-start gap-3.5">
              <div className="h-10 w-10 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 flex items-center justify-center shrink-0">
                <Undo2 className="h-5 w-5" />
              </div>
              <div className="min-w-0 flex-1">
                <h3 className="text-base font-bold text-slate-900">
                  Tem certeza que deseja desfazer esta presença?
                </h3>
                <p className="mt-1 text-xs text-slate-600 leading-relaxed">
                  Esta ação removerá o registro de chamada abaixo e cancelará qualquer envio pendente desta leitura para o SIGA.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setUndoTarget(null)}
                disabled={undoingPresence}
                className="p-1.5 -mr-1 rounded-xl text-slate-400 hover:text-slate-700"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="mt-4 rounded-xl bg-slate-50 border border-slate-200/90 p-3.5 space-y-1 text-xs">
              <p className="font-bold text-slate-900 text-sm">
                {undoTarget.student_name || 'Cartão não vinculado'}
              </p>
              <p className="text-slate-600">
                Turma: <strong>{undoTarget.turma_aula || undoTarget.student_grade_class || activeTurma}</strong>
                {' • '}Horário lido:{' '}
                <span className="font-mono">{formatTimeBR(undoTarget.occurred_at)}</span>
              </p>
              <p className="text-slate-600">
                Aula registrada:{' '}
                <strong>{undoTarget.disciplina || 'Fora da grade'}</strong>
                {undoTarget.horario_aula ? ` (${undoTarget.horario_aula})` : ''}
              </p>
            </div>

            <div className="mt-5 grid grid-cols-2 sm:flex sm:justify-end gap-2.5 pb-2 sm:pb-0">
              <button
                type="button"
                onClick={() => setUndoTarget(null)}
                disabled={undoingPresence}
                className="min-h-[44px] sm:min-h-0 rounded-xl border border-slate-200 bg-white px-4 py-2 text-xs font-bold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
              >
                Cancelar
              </button>
              <button
                type="button"
                onClick={handleConfirmUndoPresence}
                disabled={undoingPresence}
                className="min-h-[44px] sm:min-h-0 inline-flex items-center justify-center gap-1.5 rounded-xl bg-rose-600 px-4 py-2 text-xs font-bold text-white hover:bg-rose-700 disabled:opacity-50"
              >
                <Undo2 className="h-3.5 w-3.5" />
                <span>{undoingPresence ? 'Desfazendo...' : 'Sim, desfazer presença'}</span>
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ========================================================================
          MODAL: CADASTRAR NOVA SALA (Bottom Sheet no mobile)
      ======================================================================== */}
      {showSalaModal && (
        <div className="fixed inset-0 z-50 bg-slate-900/45 backdrop-blur-xs flex items-end sm:items-center justify-center p-0 sm:p-4">
          <div className="bg-white rounded-t-3xl sm:rounded-2xl max-w-md w-full p-5 sm:p-6 pb-safe shadow-2xl border border-slate-200 max-h-[90dvh] overflow-y-auto">
            <div className="w-10 h-1 rounded-full bg-slate-200 mx-auto mb-3 sm:hidden" />
            <div className="flex items-center justify-between">
              <h3 className="text-base font-bold text-slate-900">
                Cadastrar Sala de Aula
              </h3>
              <button
                onClick={() => setShowSalaModal(false)}
                className="p-2 -mr-1 rounded-xl text-slate-400 hover:text-slate-700"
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
                  className="w-full min-h-[42px] sm:min-h-0 rounded-xl border border-slate-200 px-3.5 py-2 text-base sm:text-xs font-mono"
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
                  className="w-full min-h-[42px] sm:min-h-0 rounded-xl border border-slate-200 px-3.5 py-2 text-base sm:text-xs"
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
              <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2 pt-2 pb-2 sm:pb-0">
                <button
                  type="button"
                  onClick={() => setShowSalaModal(false)}
                  className="min-h-[44px] sm:min-h-0 rounded-xl border border-slate-200 sm:border-0 px-4 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-100"
                >
                  Cancelar
                </button>
                <button
                  type="submit"
                  className="min-h-[44px] sm:min-h-0 rounded-xl bg-emerald-700 px-4 py-2 text-xs font-bold text-white hover:bg-emerald-800"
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

import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Search,
  Download,
  RefreshCw,
  ArrowDownLeft,
  ArrowUpRight,
  Undo2,
  RotateCcw,
  Plus,
  X,
  MessageSquare,
  CheckCircle2,
  UserCheck,
} from 'lucide-react';
import {
  apiRequest,
  downloadAuthenticatedFile,
  formatDateOnlyBR,
  formatTimeBR,
} from '../lib/api';
import { SCHOOL_STAGES } from '../lib/schoolClasses';
import {
  AccessEventItem,
  DashboardSummary,
  ForgotCardStudentLookup,
  Student,
} from '../types';
import { EventBadge } from '../components/EventBadge';
import { ObservationModal } from '../components/ObservationModal';
import { StatusLegendBox } from '../components/StatusLegendBox';

type ActiveTab = 'feed' | 'present' | 'notes';

export function DashboardPage() {
  const [data, setData] = useState<DashboardSummary | null>(null);
  const [activeTab, setActiveTab] = useState<ActiveTab>('feed');
  const [toast, setToast] = useState<string | null>(null);
  const [syncing, setSyncing] = useState(false);
  const [actingId, setActingId] = useState<number | null>(null);
  const [downloadingPdf, setDownloadingPdf] = useState(false);
  const [closingDay, setClosingDay] = useState(false);
  const [obsTarget, setObsTarget] = useState<AccessEventItem | null>(null);

  // Modal de dupla verificação para Desfazer na Portaria
  const [undoGateTarget, setUndoGateTarget] = useState<AccessEventItem | null>(null);

  // Modal de Saída Antecipada Autorizada (Item 4: "Autorizado por")
  const [earlyExitTarget, setEarlyExitTarget] = useState<{
    mode: 'event' | 'student';
    event?: AccessEventItem;
    studentId?: number;
    studentName: string;
    gradeClass?: string | null;
  } | null>(null);
  const [authorizedByInput, setAuthorizedByInput] = useState('');
  const [earlyExitReason, setEarlyExitReason] = useState(
    'Saída antecipada autorizada (responsável / consulta médica)'
  );

  // Spotlight clean search: "Registrar aluno sem cartão"
  const [query, setQuery] = useState('');
  const [manualNote, setManualNote] = useState('');
  const [results, setResults] = useState<ForgotCardStudentLookup[]>([]);
  const [searching, setSearching] = useState(false);
  const [submittingId, setSubmittingId] = useState<number | null>(null);

  // Filtro leve dentro da aba "Presentes" e "Passagens recentes"
  const [presentFilter, setPresentFilter] = useState('');
  const [feedFilter, setFeedFilter] = useState('');

  // Modal minimalista para cadastrar aluno novo na portaria
  const [showNewModal, setShowNewModal] = useState(false);
  const [newName, setNewName] = useState('');
  const [newCode, setNewCode] = useState('');
  const [newClass, setNewClass] = useState('1º Ano EF');
  const [savingNew, setSavingNew] = useState(false);

  const showMessage = (msg: string) => {
    setToast(msg);
    setTimeout(() => {
      setToast((curr) => (curr === msg ? null : curr));
    }, 4500);
  };

  const loadDashboard = useCallback(async () => {
    try {
      const summary = await apiRequest<DashboardSummary>('/api/v1/dashboard/today');
      setData(summary);
    } catch (err) {
      console.error(err);
    }
  }, []);

  useEffect(() => {
    loadDashboard();
    const timer = setInterval(loadDashboard, 5000);
    return () => clearInterval(timer);
  }, [loadDashboard]);

  // Busca Spotlight com debounce leve
  useEffect(() => {
    const trimmed = query.trim();
    if (!trimmed) {
      setResults([]);
      return;
    }
    const t = setTimeout(async () => {
      setSearching(true);
      try {
        const list = await apiRequest<ForgotCardStudentLookup[]>(
          `/api/v1/portaria/quick-lookup?q=${encodeURIComponent(trimmed)}&limit=6`
        );
        setResults(list);
      } finally {
        setSearching(false);
      }
    }, 160);
    return () => clearTimeout(t);
  }, [query]);

  const handleManualPass = async (
    studentId: number,
    studentName: string,
    direction: 'ENTRY' | 'EXIT'
  ) => {
    setSubmittingId(studentId);
    try {
      await apiRequest('/api/v1/events/manual', {
        method: 'POST',
        body: JSON.stringify({
          student_id: studentId,
          forced_direction: direction,
          reason:
            manualNote.trim() || 'Registro nominal na portaria (sem cartão)',
        }),
      });
      setQuery('');
      setManualNote('');
      setResults([]);
      showMessage(
        `${direction === 'ENTRY' ? 'Entrada' : 'Saída'} registrada para ${studentName}.`
      );
      await loadDashboard();
    } catch (err) {
      showMessage(err instanceof Error ? err.message : 'Erro ao registrar passagem.');
    } finally {
      setSubmittingId(null);
    }
  };

  const handleQuickCreateStudent = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingNew(true);
    try {
      const created = await apiRequest<Student>('/api/v1/students', {
        method: 'POST',
        body: JSON.stringify({
          full_name: newName.trim(),
          enrollment_code: newCode.trim(),
          grade_class: newClass.trim(),
          card_uid: null,
          is_active: true,
        }),
      });
      await apiRequest('/api/v1/events/manual', {
        method: 'POST',
        body: JSON.stringify({
          student_id: created.id,
          forced_direction: 'ENTRY',
          reason: 'Primeiro acesso cadastrado na portaria (sem cartão)',
        }),
      });
      setShowNewModal(false);
      setQuery('');
      showMessage(`${created.full_name} cadastrado(a) com entrada registrada.`);
      await loadDashboard();
    } catch (err) {
      showMessage(err instanceof Error ? err.message : 'Erro ao cadastrar aluno.');
    } finally {
      setSavingNew(false);
    }
  };

  const handleToggleIgnore = async (ev: AccessEventItem) => {
    // Restaurar leitura já ignorada pode ser direto; Desfazer exige confirmação em popup
    if (!ev.is_ignored) {
      setUndoGateTarget(ev);
      return;
    }
    setActingId(ev.id);
    try {
      await apiRequest(`/api/v1/events/${ev.id}/operator-action`, {
        method: 'PATCH',
        body: JSON.stringify({
          is_ignored: false,
          observation: 'Leitura restaurada',
        }),
      });
      showMessage('Leitura restaurada.');
      await loadDashboard();
    } finally {
      setActingId(null);
    }
  };

  const handleConfirmUndoGateEvent = async () => {
    if (!undoGateTarget) return;
    setActingId(undoGateTarget.id);
    try {
      await apiRequest(`/api/v1/events/${undoGateTarget.id}/operator-action`, {
        method: 'PATCH',
        body: JSON.stringify({
          is_ignored: true,
          observation: 'Leitura desfeita pela portaria (passagem por engano)',
        }),
      });
      setUndoGateTarget(null);
      showMessage('Leitura desfeita e dia do aluno recalculado.');
      await loadDashboard();
    } finally {
      setActingId(null);
    }
  };

  const openAuthorizedExitModalForEvent = (ev: AccessEventItem) => {
    setAuthorizedByInput('');
    setEarlyExitReason('Saída antecipada autorizada');
    setEarlyExitTarget({
      mode: 'event',
      event: ev,
      studentName: ev.student_name || ev.card_uid,
      gradeClass: ev.grade_class,
    });
  };

  const openAuthorizedExitModalForStudent = (
    studentId: number,
    studentName: string,
    gradeClass: string
  ) => {
    setAuthorizedByInput('');
    setEarlyExitReason('Saída antecipada autorizada na portaria');
    setEarlyExitTarget({
      mode: 'student',
      studentId,
      studentName,
      gradeClass,
    });
  };

  const handleSubmitAuthorizedExit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!earlyExitTarget || !authorizedByInput.trim()) return;
    const authBy = authorizedByInput.trim();

    if (earlyExitTarget.mode === 'event' && earlyExitTarget.event) {
      setActingId(earlyExitTarget.event.id);
      try {
        await apiRequest(
          `/api/v1/events/${earlyExitTarget.event.id}/operator-action`,
          {
            method: 'PATCH',
            body: JSON.stringify({
              forced_direction: 'EXIT',
              authorized_by: authBy,
              observation: earlyExitReason.trim() || 'Saída antecipada autorizada',
            }),
          }
        );
        setEarlyExitTarget(null);
        showMessage(`Saída liberada (autorizada por ${authBy}).`);
        await loadDashboard();
      } finally {
        setActingId(null);
      }
    } else if (earlyExitTarget.mode === 'student' && earlyExitTarget.studentId) {
      setSubmittingId(earlyExitTarget.studentId);
      try {
        await apiRequest('/api/v1/events/manual', {
          method: 'POST',
          body: JSON.stringify({
            student_id: earlyExitTarget.studentId,
            forced_direction: 'EXIT',
            authorized_by: authBy,
            reason: earlyExitReason.trim() || 'Saída antecipada autorizada',
          }),
        });
        setEarlyExitTarget(null);
        showMessage(
          `Saída registrada para ${earlyExitTarget.studentName} (autorizada por ${authBy}).`
        );
        await loadDashboard();
      } finally {
        setSubmittingId(null);
      }
    }
  };

  const handleCloseOpenEntriesNow = async () => {
    setClosingDay(true);
    try {
      const res = await apiRequest<{ closed_count: number }>(
        '/api/v1/portaria/close-day',
        { method: 'POST' }
      );
      showMessage(
        res.closed_count > 0
          ? `Fechamento concluído: ${res.closed_count} aluno(s) marcados com saída não registrada.`
          : 'Nenhum aluno com saída em aberto no momento.'
      );
      await loadDashboard();
    } catch (err) {
      showMessage(err instanceof Error ? err.message : 'Erro ao fechar saídas.');
    } finally {
      setClosingDay(false);
    }
  };

  const handleSaveObservation = async (note: string) => {
    if (!obsTarget) return;
    setActingId(obsTarget.id);
    try {
      await apiRequest(`/api/v1/events/${obsTarget.id}/operator-action`, {
        method: 'PATCH',
        body: JSON.stringify({ observation: note }),
      });
      setObsTarget(null);
      showMessage('Observação salva na planilha de auditoria.');
      await loadDashboard();
    } finally {
      setActingId(null);
    }
  };

  const handleSyncReader = async () => {
    if (!data?.devices?.length) return;
    setSyncing(true);
    try {
      const res = await apiRequest<{ message: string }>(
        `/api/v1/devices/${data.devices[0].id}/sync`,
        { method: 'POST' }
      );
      showMessage(res.message);
      await loadDashboard();
    } finally {
      setSyncing(false);
    }
  };

  const handleDownloadPdf = async () => {
    setDownloadingPdf(true);
    try {
      const d = data?.school_date || 'hoje';
      await downloadAuthenticatedFile(
        '/api/v1/reports/eod-dashboard?format=pdf',
        `dashboard_fechamento_ces_${d}.pdf`
      );
      showMessage('Dashboard PDF do dia baixado.');
    } catch (err) {
      showMessage(err instanceof Error ? err.message : 'Falha ao gerar PDF.');
    } finally {
      setDownloadingPdf(false);
    }
  };

  const openNewStudentModal = (prefillName = '') => {
    setNewName(prefillName);
    setNewCode(`CES-${new Date().getFullYear()}-${Math.floor(100 + Math.random() * 899)}`);
    setShowNewModal(true);
  };

  const filteredPresent = (data?.present_students || []).filter(
    (s) =>
      s.full_name.toLowerCase().includes(presentFilter.toLowerCase()) ||
      s.grade_class.toLowerCase().includes(presentFilter.toLowerCase())
  );

  const feedTerm = feedFilter.trim().toLowerCase();
  const filteredFeed = (data?.recent_events || []).filter((ev) => {
    if (!feedTerm) return true;
    return (
      (ev.student_name || '').toLowerCase().includes(feedTerm) ||
      (ev.grade_class || '').toLowerCase().includes(feedTerm) ||
      (ev.enrollment_code || '').toLowerCase().includes(feedTerm) ||
      ev.card_uid.toLowerCase().includes(feedTerm)
    );
  });

  const mainDevice = data?.devices?.[0];

  return (
    <div className="space-y-5 sm:space-y-8">
      {/* Toast flutuante (posicionado acima da barra inferior no mobile) */}
      {toast && (
        <div className="fixed bottom-20 md:bottom-5 left-4 right-4 sm:left-auto sm:right-5 z-50 rounded-xl bg-slate-900 text-white px-4 py-3 text-xs font-medium shadow-xl flex items-center justify-between gap-3">
          <span>{toast}</span>
          <button
            onClick={() => setToast(null)}
            className="text-slate-400 hover:text-white p-0.5"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      {/* =================================================================== */}
      {/* 1. CABEÇALHO RESPONSIVO                                             */}
      {/* =================================================================== */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3.5 sm:gap-4">
        <div>
          <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500 font-medium">
            <span>{data ? formatDateOnlyBR(data.school_date) : 'Hoje'}</span>
            <span>•</span>
            <button
              onClick={handleSyncReader}
              disabled={syncing}
              className="inline-flex items-center gap-1.5 rounded-full bg-white border border-slate-200 px-2.5 py-0.5 hover:border-slate-300 text-slate-700 transition-colors touch-manipulation"
              title="Clique para sincronizar manualmente com o leitor"
            >
              <span
                className={`h-2 w-2 rounded-full ${
                  mainDevice?.is_online ? 'bg-emerald-500' : 'bg-slate-300'
                }`}
              />
              <span className="truncate max-w-[180px] sm:max-w-none">
                {mainDevice?.name || 'Leitor Principal'}
              </span>
              <RefreshCw
                className={`h-3 w-3 text-slate-400 ${syncing ? 'animate-spin' : ''}`}
              />
            </button>
          </div>
          <h1 className="text-xl sm:text-2xl font-bold tracking-tight text-slate-900 mt-1.5">
            Portaria do Dia
          </h1>
        </div>

        <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2">
          {(data?.currently_inside_count ?? 0) > 0 && (
            <button
              onClick={handleCloseOpenEntriesNow}
              disabled={closingDay}
              title="Encerra manualmente o dia marcando 'Saída não registrada' para quem esqueceu de passar o cartão (também ocorre sozinho às 23:59)"
              className="w-full sm:w-auto min-h-[44px] sm:min-h-0 inline-flex items-center justify-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-xs font-bold text-slate-700 hover:bg-slate-50 transition-all touch-manipulation"
            >
              <CheckCircle2 className="h-4 w-4 text-emerald-700 shrink-0" />
              <span>
                {closingDay ? 'Encerrando...' : 'Encerrar Saídas Pendentes'}
              </span>
            </button>
          )}

          <button
            onClick={handleDownloadPdf}
            disabled={downloadingPdf}
            className="w-full sm:w-auto min-h-[44px] sm:min-h-0 inline-flex items-center justify-center gap-2 rounded-xl bg-ces-green px-4 py-2.5 text-sm font-semibold text-white shadow-xs hover:bg-ces-greenDark active:scale-[0.99] transition-all touch-manipulation"
          >
            <Download className="h-4 w-4 shrink-0" />
            <span>
              {downloadingPdf
                ? 'Gerando PDF...'
                : 'Baixar Dashboard do Dia (PDF)'}
            </span>
          </button>
        </div>
      </div>

      {/* =================================================================== */}
      {/* 2. BARRA SPOTLIGHT: ALUNO ESQUECEU O CARTÃO                         */}
      {/* =================================================================== */}
      <div className="relative space-y-2 sm:space-y-0">
        <div className="relative flex items-center">
          <Search className="h-4 w-4 text-slate-400 absolute left-3.5 sm:left-4 pointer-events-none" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Aluno sem cartão? Digite nome ou matrícula..."
            className="w-full min-h-[48px] rounded-2xl bg-white border border-slate-200/90 pl-10 sm:pl-11 pr-10 sm:pr-32 py-3 text-base sm:text-sm text-slate-900 placeholder:text-slate-400 shadow-2xs focus:border-slate-400 focus:outline-none transition-colors"
          />
          {query ? (
            <button
              onClick={() => {
                setQuery('');
                setResults([]);
              }}
              className="absolute right-3 p-1.5 text-slate-400 hover:text-slate-700"
            >
              <X className="h-4 w-4" />
            </button>
          ) : (
            <button
              type="button"
              onClick={() => openNewStudentModal()}
              className="hidden sm:inline-flex absolute right-3 items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs font-semibold text-slate-600 hover:text-slate-900 hover:bg-slate-100 transition-colors"
            >
              <Plus className="h-3.5 w-3.5" />
              Novo aluno
            </button>
          )}
        </div>

        {/* Botão dedicado no mobile para Novo Aluno sem comprimir o campo de busca */}
        {!query && (
          <div className="sm:hidden flex justify-end">
            <button
              type="button"
              onClick={() => openNewStudentModal()}
              className="inline-flex items-center gap-1.5 rounded-xl bg-white border border-slate-200 px-3 py-1.5 text-xs font-semibold text-slate-700 active:bg-slate-100 touch-manipulation"
            >
              <Plus className="h-3.5 w-3.5 text-ces-green" />
              Cadastrar novo aluno sem cartão
            </button>
          </div>
        )}

        {/* Popover flutuante de resultados */}
        {query.trim() !== '' && (
          <div className="absolute left-0 right-0 mt-2 rounded-2xl bg-white border border-slate-200 shadow-xl z-30 overflow-hidden">
            {searching ? (
              <p className="px-4 py-4 text-xs text-slate-400">Buscando...</p>
            ) : results.length === 0 ? (
              <div className="px-4 py-4 flex flex-col sm:flex-row sm:items-center justify-between gap-2.5">
                <span className="text-xs text-slate-500">
                  Nenhum aluno encontrado para "{query}".
                </span>
                <button
                  onClick={() => openNewStudentModal(query.trim())}
                  className="self-start sm:self-auto rounded-xl bg-emerald-50 border border-emerald-200 px-3 py-2 text-xs font-bold text-ces-green hover:bg-emerald-100"
                >
                  + Cadastrar "{query.trim()}" e registrar entrada
                </button>
              </div>
            ) : (
              <div>
                <div className="px-4 py-2.5 bg-slate-50/90 border-b border-slate-100 flex items-center gap-2">
                  <MessageSquare className="h-3.5 w-3.5 text-slate-400 shrink-0" />
                  <input
                    type="text"
                    value={manualNote}
                    onChange={(e) => setManualNote(e.target.value)}
                    placeholder="Observação opcional (ex: Esqueceu cartão, Chegou c/ pai)..."
                    className="w-full bg-transparent text-base sm:text-xs text-slate-700 placeholder:text-slate-400 focus:outline-none"
                  />
                </div>
                <div className="divide-y divide-slate-100 max-h-[60dvh] overflow-y-auto">
                  {results.map((item) => (
                    <div
                      key={item.student_id}
                      className="p-3.5 sm:px-4 sm:py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2.5 sm:gap-4 hover:bg-slate-50/80"
                    >
                      <div className="min-w-0">
                        <p className="text-sm font-bold sm:font-semibold text-slate-900 truncate">
                          {item.full_name}
                        </p>
                        <p className="text-xs text-slate-500">
                          {item.grade_class} • {item.enrollment_code}
                          {item.currently_inside
                            ? ' • Na escola agora'
                            : ' • Fora da escola'}
                        </p>
                      </div>

                      <button
                        disabled={submittingId === item.student_id}
                        onClick={() =>
                          handleManualPass(
                            item.student_id,
                            item.full_name,
                            item.suggested_action
                          )
                        }
                        className={`w-full sm:w-auto min-h-[40px] sm:min-h-0 inline-flex items-center justify-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-bold text-white shrink-0 transition-colors touch-manipulation ${
                          item.suggested_action === 'ENTRY'
                            ? 'bg-ces-green hover:bg-ces-greenDark'
                            : 'bg-sky-600 hover:bg-sky-700'
                        }`}
                      >
                        {item.suggested_action === 'ENTRY' ? (
                          <>
                            <ArrowDownLeft className="h-3.5 w-3.5" />
                            Registrar Entrada
                          </>
                        ) : (
                          <>
                            <ArrowUpRight className="h-3.5 w-3.5" />
                            Registrar Saída
                          </>
                        )}
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Aviso de cartão novo não vinculado */}
      {data && data.unresolved_unknown_cards.length > 0 && (
        <div className="rounded-2xl bg-amber-50/80 border border-amber-200/80 px-4 py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2 sm:gap-4 text-xs">
          <span className="text-amber-900">
            Cartão recém-encostado sem aluno associado:{' '}
            <strong className="font-mono">
              {data.unresolved_unknown_cards[0].card_uid}
            </strong>
          </span>
          <Link
            to="/alunos"
            className="self-start sm:self-auto rounded-lg bg-white border border-amber-300 px-3 py-1.5 font-bold text-amber-900 hover:bg-amber-100 shrink-0"
          >
            Vincular aluno →
          </Link>
        </div>
      )}

      {/* =================================================================== */}
      {/* 3. QUATRO INDICADORES                                               */}
      {/* =================================================================== */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4">
        <div className="bg-white rounded-2xl border border-slate-200/80 p-4 sm:p-5">
          <p className="text-xs font-medium text-slate-500">Na escola agora</p>
          <p className="mt-1.5 sm:mt-2 text-2xl sm:text-3xl font-bold tracking-tight text-slate-900 tabular-nums">
            {data?.currently_inside_count ?? 0}
          </p>
          <p className="mt-1 text-[11px] sm:text-xs text-slate-400">
            de {data?.total_active_students ?? 0} matriculados
          </p>
        </div>

        <div className="bg-white rounded-2xl border border-slate-200/80 p-4 sm:p-5">
          <p className="text-xs font-medium text-slate-500">Presença hoje</p>
          <p className="mt-1.5 sm:mt-2 text-2xl sm:text-3xl font-bold tracking-tight text-slate-900 tabular-nums">
            {data?.attendance_rate_today ?? 0}%
          </p>
          <p className="mt-1 text-[11px] sm:text-xs text-slate-400">
            média 7 dias: {data?.avg_attendance_rate_7d ?? 0}%
          </p>
        </div>

        <div className="bg-white rounded-2xl border border-slate-200/80 p-4 sm:p-5">
          <p className="text-xs font-medium text-slate-500">Entradas</p>
          <p className="mt-1.5 sm:mt-2 text-2xl sm:text-3xl font-bold tracking-tight text-slate-900 tabular-nums">
            {data?.entries_today ?? 0}
          </p>
          <p className="mt-1 text-[11px] sm:text-xs text-slate-400">
            {data?.manual_forgot_card_today ?? 0} sem cartão
          </p>
        </div>

        <div className="bg-white rounded-2xl border border-slate-200/80 p-4 sm:p-5">
          <p className="text-xs font-medium text-slate-500">Saídas</p>
          <p className="mt-1.5 sm:mt-2 text-2xl sm:text-3xl font-bold tracking-tight text-slate-900 tabular-nums">
            {data?.exits_today ?? 0}
          </p>
          <p className="mt-1 text-[11px] sm:text-xs text-slate-400">
            {data?.blocked_early_exits_today ?? 0} enganos protegidos
          </p>
        </div>
      </div>

      {/* Legenda dos Status */}
      <StatusLegendBox variant="portaria" />

      {/* =================================================================== */}
      {/* 4. ÁREA PRINCIPAL COM CONTROLE SEGMENTADO                           */}
      {/* =================================================================== */}
      <section className="bg-white rounded-2xl border border-slate-200/80 overflow-hidden">
        <div className="p-3.5 sm:px-5 sm:py-4 border-b border-slate-100 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          {/* Segmented Control: 3 colunas iguais no mobile */}
          <div className="grid grid-cols-3 sm:inline-flex rounded-xl bg-slate-100/90 p-1 w-full sm:w-auto gap-1">
            <button
              onClick={() => setActiveTab('feed')}
              className={`rounded-lg px-2 sm:px-3.5 py-2 sm:py-1.5 text-xs font-semibold transition-all text-center truncate ${
                activeTab === 'feed'
                  ? 'bg-white text-slate-900 shadow-2xs'
                  : 'text-slate-500 hover:text-slate-900'
              }`}
            >
              <span className="sm:hidden">
                Passagens ({data?.recent_events.length ?? 0})
              </span>
              <span className="hidden sm:inline">
                Passagens recentes ({data?.recent_events.length ?? 0})
              </span>
            </button>
            <button
              onClick={() => setActiveTab('present')}
              className={`rounded-lg px-2 sm:px-3.5 py-2 sm:py-1.5 text-xs font-semibold transition-all text-center truncate ${
                activeTab === 'present'
                  ? 'bg-white text-slate-900 shadow-2xs'
                  : 'text-slate-500 hover:text-slate-900'
              }`}
            >
              <span className="sm:hidden">
                Presentes ({data?.currently_inside_count ?? 0})
              </span>
              <span className="hidden sm:inline">
                Presentes agora ({data?.currently_inside_count ?? 0})
              </span>
            </button>
            <button
              onClick={() => setActiveTab('notes')}
              className={`rounded-lg px-2 sm:px-3.5 py-2 sm:py-1.5 text-xs font-semibold transition-all text-center truncate ${
                activeTab === 'notes'
                  ? 'bg-white text-slate-900 shadow-2xs'
                  : 'text-slate-500 hover:text-slate-900'
              }`}
            >
              <span className="sm:hidden">
                Notas ({data?.observations.length ?? 0})
              </span>
              <span className="hidden sm:inline">
                Observações ({data?.observations.length ?? 0})
              </span>
            </button>
          </div>

          {activeTab === 'feed' && (
            <div className="relative w-full sm:w-64">
              <Search className="h-3.5 w-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
              <input
                type="text"
                value={feedFilter}
                onChange={(e) => setFeedFilter(e.target.value)}
                placeholder="Buscar aluno p/ observação..."
                className="w-full min-h-[40px] sm:min-h-0 rounded-xl border border-slate-200 pl-8 pr-8 py-2 sm:py-1.5 text-base sm:text-xs text-slate-800 focus:border-slate-400 focus:outline-none"
              />
              {feedFilter && (
                <button
                  type="button"
                  onClick={() => setFeedFilter('')}
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-700"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              )}
            </div>
          )}

          {activeTab === 'present' && (
            <input
              type="text"
              value={presentFilter}
              onChange={(e) => setPresentFilter(e.target.value)}
              placeholder="Filtrar por nome ou turma..."
              className="w-full sm:w-56 min-h-[40px] sm:min-h-0 rounded-xl border border-slate-200 px-3.5 py-2 sm:py-1.5 text-base sm:text-xs text-slate-800 focus:border-slate-400 focus:outline-none"
            />
          )}
        </div>

        {/* ABA 1: PASSAGENS RECENTES */}
        {activeTab === 'feed' && (
          <>
            {!data || filteredFeed.length === 0 ? (
              <div className="py-14 px-4 text-center text-sm text-slate-400">
                {feedTerm
                  ? `Nenhuma passagem encontrada para "${feedFilter}".`
                  : 'Nenhuma passagem registrada hoje até o momento.'}
              </div>
            ) : (
              <>
                {/* VISÃO MOBILE (< md): Cards de Passagem com Ações 100% Acessíveis ao Toque */}
                <div className="md:hidden divide-y divide-slate-100">
                  {filteredFeed.map((ev) => (
                    <div
                      key={ev.id}
                      className={`p-4 space-y-2.5 ${
                        ev.is_ignored ? 'opacity-50 bg-slate-50/40' : ''
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="text-sm font-bold text-slate-900">
                              {ev.student_name || 'Cartão não vinculado'}
                            </span>
                            {ev.is_manual_entry && (
                              <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold text-slate-500">
                                sem cartão
                              </span>
                            )}
                          </div>
                          <p className="text-xs text-slate-500 mt-0.5">
                            {ev.grade_class || `UID: ${ev.card_uid}`} •{' '}
                            <span className="font-mono">{formatTimeBR(ev.occurred_at)}</span>
                          </p>
                        </div>
                        <EventBadge type={ev.event_type} />
                      </div>

                      {ev.observation && (
                        <p className="rounded-xl bg-slate-50 border border-slate-200/70 px-3 py-2 text-xs text-slate-600">
                          {ev.observation}
                        </p>
                      )}

                      <div className="flex flex-wrap items-center gap-2 pt-1">
                        {ev.event_type === 'BLOCKED_EARLY_EXIT' && !ev.is_ignored && (
                          <button
                            disabled={actingId === ev.id}
                            onClick={() => openAuthorizedExitModalForEvent(ev)}
                            className="min-h-[36px] rounded-xl bg-sky-50 border border-sky-200 px-3 py-1.5 text-xs font-bold text-sky-800 active:bg-sky-100 touch-manipulation"
                          >
                            Autorizar saída
                          </button>
                        )}

                        <button
                          disabled={actingId === ev.id}
                          onClick={() => setObsTarget(ev)}
                          className="min-h-[36px] inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 active:bg-slate-50 touch-manipulation"
                        >
                          <MessageSquare className="h-3.5 w-3.5 text-slate-500" />
                          <span>{ev.observation ? 'Editar nota' : 'Observação'}</span>
                        </button>

                        {ev.student_id && (
                          <button
                            disabled={actingId === ev.id}
                            onClick={() => handleToggleIgnore(ev)}
                            className="min-h-[36px] inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-600 active:text-rose-700 active:bg-rose-50 touch-manipulation ml-auto"
                          >
                            {ev.is_ignored ? (
                              <>
                                <RotateCcw className="h-3.5 w-3.5" />
                                <span>Restaurar</span>
                              </>
                            ) : (
                              <>
                                <Undo2 className="h-3.5 w-3.5" />
                                <span>Desfazer</span>
                              </>
                            )}
                          </button>
                        )}
                      </div>
                    </div>
                  ))}
                </div>

                {/* VISÃO DESKTOP (md+): Tabela Tradicional */}
                <div className="hidden md:block overflow-x-auto">
                  <table className="w-full text-left border-collapse">
                    <thead>
                      <tr className="border-b border-slate-100 text-[11px] font-medium text-slate-400">
                        <th className="py-3 px-5 font-medium">Horário</th>
                        <th className="py-3 px-5 font-medium">Aluno</th>
                        <th className="py-3 px-5 font-medium">Turma</th>
                        <th className="py-3 px-5 font-medium">Movimentação</th>
                        <th className="py-3 px-5 font-medium text-right">Ações</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 text-sm">
                      {filteredFeed.map((ev) => (
                        <tr
                          key={ev.id}
                          className={`group hover:bg-slate-50/60 transition-colors ${
                            ev.is_ignored ? 'opacity-45' : ''
                          }`}
                        >
                          <td className="py-3.5 px-5 whitespace-nowrap font-mono text-xs text-slate-500">
                            {formatTimeBR(ev.occurred_at)}
                          </td>

                          <td className="py-3.5 px-5">
                            <div className="flex items-center gap-2">
                              <span className="font-medium text-slate-900">
                                {ev.student_name || 'Cartão não vinculado'}
                              </span>
                              {ev.is_manual_entry && (
                                <span className="text-[11px] text-slate-400">
                                  • sem cartão
                                </span>
                              )}
                            </div>
                            {ev.observation && (
                              <p className="text-xs text-slate-400 mt-0.5">
                                {ev.observation}
                              </p>
                            )}
                          </td>

                          <td className="py-3.5 px-5 text-xs text-slate-500">
                            {ev.grade_class || ev.card_uid}
                          </td>

                          <td className="py-3.5 px-5 whitespace-nowrap">
                            <EventBadge type={ev.event_type} />
                          </td>

                          <td className="py-3.5 px-5 whitespace-nowrap text-right">
                            <div className="inline-flex items-center gap-2 opacity-85 group-hover:opacity-100">
                              {ev.event_type === 'BLOCKED_EARLY_EXIT' &&
                                !ev.is_ignored && (
                                  <button
                                    disabled={actingId === ev.id}
                                    onClick={() => openAuthorizedExitModalForEvent(ev)}
                                    className="text-xs font-medium text-sky-700 hover:underline"
                                  >
                                    Autorizar saída
                                  </button>
                                )}

                              <button
                                disabled={actingId === ev.id}
                                onClick={() => setObsTarget(ev)}
                                title="Adicionar ou editar observação para a planilha"
                                className="inline-flex items-center gap-1 text-xs font-medium text-slate-500 hover:text-slate-900 rounded px-1.5 py-0.5"
                              >
                                <MessageSquare className="h-3.5 w-3.5" />
                                <span>Observação</span>
                              </button>

                              {ev.student_id && (
                                <button
                                  disabled={actingId === ev.id}
                                  onClick={() => handleToggleIgnore(ev)}
                                  className="inline-flex items-center gap-1 text-xs font-medium text-slate-500 hover:text-rose-600 transition-colors"
                                  title={
                                    ev.is_ignored
                                      ? 'Restaurar leitura'
                                      : 'Desfazer leitura por engano'
                                  }
                                >
                                  {ev.is_ignored ? (
                                    <>
                                      <RotateCcw className="h-3.5 w-3.5" />
                                      <span>Restaurar</span>
                                    </>
                                  ) : (
                                    <>
                                      <Undo2 className="h-3.5 w-3.5" />
                                      <span>Desfazer</span>
                                    </>
                                  )}
                                </button>
                              )}
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            )}
          </>
        )}

        {/* ABA 2: PRESENTES AGORA */}
        {activeTab === 'present' && (
          <div className="divide-y divide-slate-100">
            {filteredPresent.length === 0 ? (
              <p className="py-14 px-4 text-center text-sm text-slate-400">
                Nenhum aluno presente na escola neste momento.
              </p>
            ) : (
              filteredPresent.map((st) => (
                <div
                  key={st.student_id}
                  className="p-4 sm:px-5 sm:py-3.5 flex items-center justify-between gap-3 sm:gap-4 hover:bg-slate-50/60"
                >
                  <div className="min-w-0">
                    <p className="text-sm font-semibold sm:font-medium text-slate-900 truncate">
                      {st.full_name}
                    </p>
                    <p className="text-xs text-slate-400 mt-0.5">
                      {st.grade_class} • Entrada às{' '}
                      {formatTimeBR(st.entered_at).slice(0, 5)}
                    </p>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <button
                      onClick={() =>
                        openAuthorizedExitModalForStudent(
                          st.student_id,
                          st.full_name,
                          st.grade_class
                        )
                      }
                      className="min-h-[38px] sm:min-h-0 inline-flex items-center gap-1.5 rounded-xl sm:rounded-lg border border-sky-200 bg-sky-50/70 px-3 py-1.5 text-xs font-bold text-sky-800 hover:bg-sky-100 transition-colors touch-manipulation"
                    >
                      <UserCheck className="h-3.5 w-3.5" />
                      <span>Saída autorizada</span>
                    </button>
                  </div>
                </div>
              ))
            )}
          </div>
        )}

        {/* ABA 3: OBSERVAÇÕES DO DIA */}
        {activeTab === 'notes' && (
          <div className="divide-y divide-slate-100">
            {!data || data.observations.length === 0 ? (
              <p className="py-14 px-4 text-center text-sm text-slate-400">
                Nenhuma observação ou ocorrência registrada hoje.
              </p>
            ) : (
              data.observations.map((obs, idx) => (
                <div key={idx} className="p-4 sm:px-5 sm:py-4">
                  <div className="flex items-center justify-between text-xs text-slate-400">
                    <span>{obs.category}</span>
                    {obs.occurred_at && (
                      <span className="font-mono">
                        {formatTimeBR(obs.occurred_at).slice(0, 5)}
                      </span>
                    )}
                  </div>
                  <p className="text-sm font-semibold sm:font-medium text-slate-900 mt-0.5">
                    {obs.title}
                  </p>
                  <p className="text-xs text-slate-500 mt-0.5">{obs.detail}</p>
                </div>
              ))
            )}
          </div>
        )}
      </section>

      {/* Modal Novo Aluno na Portaria (Bottom Sheet no mobile) */}
      {showNewModal && (
        <div className="fixed inset-0 z-50 bg-slate-900/45 backdrop-blur-xs flex items-end sm:items-center justify-center p-0 sm:p-4">
          <div className="bg-white rounded-t-3xl sm:rounded-2xl max-w-md w-full p-5 sm:p-6 pb-safe shadow-2xl border border-slate-100 max-h-[92dvh] overflow-y-auto">
            <div className="w-10 h-1 rounded-full bg-slate-200 mx-auto mb-3 sm:hidden" />
            <div className="flex items-center justify-between">
              <h3 className="text-base font-bold text-slate-900">
                Novo aluno sem cartão
              </h3>
              <button
                onClick={() => setShowNewModal(false)}
                className="p-2 -mr-1 rounded-xl text-slate-400 hover:text-slate-700"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <p className="text-xs text-slate-500 mt-0.5">
              Cadastra o aluno e já registra a entrada de hoje.
            </p>

            <form onSubmit={handleQuickCreateStudent} className="mt-4 space-y-4">
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">
                  Nome completo
                </label>
                <input
                  type="text"
                  required
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  className="w-full min-h-[44px] sm:min-h-0 rounded-xl border border-slate-200 px-3.5 py-2.5 sm:py-2 text-base sm:text-sm focus:border-slate-400 focus:outline-none"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-semibold text-slate-600 mb-1">
                    Matrícula
                  </label>
                  <input
                    type="text"
                    required
                    value={newCode}
                    onChange={(e) => setNewCode(e.target.value)}
                    className="w-full min-h-[44px] sm:min-h-0 rounded-xl border border-slate-200 px-3.5 py-2.5 sm:py-2 text-base sm:text-sm font-mono focus:border-slate-400 focus:outline-none"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-600 mb-1">
                    Turma
                  </label>
                  <select
                    value={newClass}
                    onChange={(e) => setNewClass(e.target.value)}
                    className="w-full min-h-[44px] sm:min-h-0 rounded-xl border border-slate-200 px-3 py-2.5 sm:py-2 text-base sm:text-sm bg-white focus:border-slate-400 focus:outline-none"
                  >
                    {SCHOOL_STAGES.map((st) => (
                      <optgroup key={st.id} label={st.label}>
                        {st.classes.map((cls) => (
                          <option key={cls} value={cls}>
                            {cls}
                          </option>
                        ))}
                      </optgroup>
                    ))}
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2 pt-3 pb-2 sm:pb-0">
                <button
                  type="button"
                  onClick={() => setShowNewModal(false)}
                  className="min-h-[44px] sm:min-h-0 rounded-xl border border-slate-200 sm:border-0 px-4 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-100"
                >
                  Cancelar
                </button>
                <button
                  type="submit"
                  disabled={savingNew}
                  className="min-h-[44px] sm:min-h-0 rounded-xl bg-ces-green px-4 py-2 text-xs font-bold text-white hover:bg-ces-greenDark disabled:opacity-50"
                >
                  {savingNew ? 'Salvando...' : 'Cadastrar e Entrar'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      <ObservationModal
        open={Boolean(obsTarget)}
        studentLabel={obsTarget?.student_name || obsTarget?.card_uid || ''}
        timeLabel={obsTarget ? formatTimeBR(obsTarget.occurred_at) : ''}
        initialValue={obsTarget?.observation || ''}
        saving={obsTarget !== null && actingId === obsTarget.id}
        onClose={() => setObsTarget(null)}
        onSave={handleSaveObservation}
      />

      {/* Modal de Dupla Confirmação para Desfazer na Portaria */}
      {undoGateTarget && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-xs flex items-end sm:items-center justify-center p-0 sm:p-4">
          <div className="bg-white rounded-t-3xl sm:rounded-2xl max-w-md w-full p-5 sm:p-6 pb-safe shadow-2xl border border-slate-200">
            <div className="w-10 h-1 rounded-full bg-slate-200 mx-auto mb-3 sm:hidden" />
            <div className="flex items-start gap-3.5">
              <div className="h-10 w-10 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 flex items-center justify-center shrink-0">
                <Undo2 className="h-5 w-5" />
              </div>
              <div className="min-w-0 flex-1">
                <h3 className="text-base font-bold text-slate-900">
                  Tem certeza que deseja desfazer esta passagem?
                </h3>
                <p className="mt-1 text-xs text-slate-600 leading-relaxed">
                  A leitura será marcada como ignorada por engano e o estado de presença/saída do aluno hoje será recalculado automaticamente.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setUndoGateTarget(null)}
                disabled={actingId === undoGateTarget.id}
                className="p-1.5 -mr-1 rounded-xl text-slate-400 hover:text-slate-700"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="mt-4 rounded-xl bg-slate-50 border border-slate-200/90 p-3.5 space-y-1 text-xs">
              <p className="font-bold text-slate-900 text-sm">
                {undoGateTarget.student_name || 'Cartão não vinculado'}
              </p>
              <p className="text-slate-600">
                {undoGateTarget.grade_class || undoGateTarget.card_uid} • Horário:{' '}
                <span className="font-mono">
                  {formatTimeBR(undoGateTarget.occurred_at)}
                </span>
              </p>
            </div>

            <div className="mt-5 grid grid-cols-2 sm:flex sm:justify-end gap-2.5 pb-2 sm:pb-0">
              <button
                type="button"
                onClick={() => setUndoGateTarget(null)}
                disabled={actingId === undoGateTarget.id}
                className="min-h-[44px] sm:min-h-0 rounded-xl border border-slate-200 bg-white px-4 py-2 text-xs font-bold text-slate-700 hover:bg-slate-50"
              >
                Cancelar
              </button>
              <button
                type="button"
                onClick={handleConfirmUndoGateEvent}
                disabled={actingId === undoGateTarget.id}
                className="min-h-[44px] sm:min-h-0 inline-flex items-center justify-center gap-1.5 rounded-xl bg-rose-600 px-4 py-2 text-xs font-bold text-white hover:bg-rose-700 disabled:opacity-50"
              >
                <Undo2 className="h-3.5 w-3.5" />
                <span>
                  {actingId === undoGateTarget.id
                    ? 'Desfazendo...'
                    : 'Sim, desfazer passagem'}
                </span>
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Modal de Saída Antecipada Autorizada (Item 4) */}
      {earlyExitTarget && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-xs flex items-end sm:items-center justify-center p-0 sm:p-4">
          <div className="bg-white rounded-t-3xl sm:rounded-2xl max-w-md w-full p-5 sm:p-6 pb-safe shadow-2xl border border-slate-200">
            <div className="w-10 h-1 rounded-full bg-slate-200 mx-auto mb-3 sm:hidden" />
            <div className="flex items-center justify-between">
              <h3 className="text-base font-bold text-slate-900">
                Saída Antecipada / Autorizada
              </h3>
              <button
                type="button"
                onClick={() => setEarlyExitTarget(null)}
                className="p-2 -mr-1 rounded-xl text-slate-400 hover:text-slate-700"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <p className="text-xs text-slate-500 mt-0.5">
              Aluno(a): <strong>{earlyExitTarget.studentName}</strong>
              {earlyExitTarget.gradeClass ? ` (${earlyExitTarget.gradeClass})` : ''}
            </p>

            <form onSubmit={handleSubmitAuthorizedExit} className="mt-4 space-y-4">
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Autorizado por (obrigatório)
                </label>
                <input
                  type="text"
                  required
                  value={authorizedByInput}
                  onChange={(e) => setAuthorizedByInput(e.target.value)}
                  placeholder="Ex.: Mãe Maria, Pai João, Coord. Ana..."
                  className="w-full min-h-[44px] sm:min-h-0 rounded-xl border border-slate-200 px-3.5 py-2.5 sm:py-2 text-base sm:text-xs focus:border-slate-400 focus:outline-none"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Motivo / Observação
                </label>
                <input
                  type="text"
                  value={earlyExitReason}
                  onChange={(e) => setEarlyExitReason(e.target.value)}
                  placeholder="Ex.: Consulta médica, responsável retirou..."
                  className="w-full min-h-[44px] sm:min-h-0 rounded-xl border border-slate-200 px-3.5 py-2.5 sm:py-2 text-base sm:text-xs focus:border-slate-400 focus:outline-none"
                />
              </div>

              <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2 pt-2 pb-2 sm:pb-0">
                <button
                  type="button"
                  onClick={() => setEarlyExitTarget(null)}
                  className="min-h-[44px] sm:min-h-0 rounded-xl border border-slate-200 sm:border-0 px-4 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-100"
                >
                  Cancelar
                </button>
                <button
                  type="submit"
                  disabled={!authorizedByInput.trim()}
                  className="min-h-[44px] sm:min-h-0 rounded-xl bg-sky-600 px-4 py-2 text-xs font-bold text-white hover:bg-sky-700 disabled:opacity-40"
                >
                  Confirmar Saída
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}

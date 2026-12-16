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
  FileText,
  FileSpreadsheet,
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

type ActiveTab = 'feed' | 'present' | 'notes';

export function DashboardPage() {
  const [data, setData] = useState<DashboardSummary | null>(null);
  const [activeTab, setActiveTab] = useState<ActiveTab>('feed');
  const [toast, setToast] = useState<string | null>(null);
  const [syncing, setSyncing] = useState(false);
  const [actingId, setActingId] = useState<number | null>(null);
  const [showDownloadMenu, setShowDownloadMenu] = useState(false);
  const [downloadingFormat, setDownloadingFormat] = useState<'pdf' | 'xlsx' | null>(null);

  // Spotlight clean search: "Registrar aluno sem cartão"
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<ForgotCardStudentLookup[]>([]);
  const [searching, setSearching] = useState(false);
  const [submittingId, setSubmittingId] = useState<number | null>(null);

  // Filtro leve dentro da aba "Presentes"
  const [presentFilter, setPresentFilter] = useState('');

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
          reason: 'Registro nominal na portaria (sem cartão)',
        }),
      });
      setQuery('');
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
    setActingId(ev.id);
    try {
      const nextIgnored = !ev.is_ignored;
      await apiRequest(`/api/v1/events/${ev.id}/operator-action`, {
        method: 'PATCH',
        body: JSON.stringify({
          is_ignored: nextIgnored,
          observation: nextIgnored
            ? 'Leitura desfeita (passagem por engano)'
            : 'Leitura restaurada',
        }),
      });
      showMessage(
        nextIgnored
          ? 'Leitura desfeita e dia do aluno recalculado.'
          : 'Leitura restaurada.'
      );
      await loadDashboard();
    } finally {
      setActingId(null);
    }
  };

  const handleConfirmEarlyExit = async (ev: AccessEventItem) => {
    setActingId(ev.id);
    try {
      await apiRequest(`/api/v1/events/${ev.id}/operator-action`, {
        method: 'PATCH',
        body: JSON.stringify({
          forced_direction: 'EXIT',
          observation: 'Saída antecipada confirmada pela portaria',
        }),
      });
      showMessage('Saída confirmada.');
      await loadDashboard();
    } finally {
      setActingId(null);
    }
  };

  const handleEditObservation = async (ev: AccessEventItem) => {
    const note = window.prompt(
      `Observação para ${ev.student_name || ev.card_uid}:`,
      ev.observation || ''
    );
    if (note === null) return;
    setActingId(ev.id);
    try {
      await apiRequest(`/api/v1/events/${ev.id}/operator-action`, {
        method: 'PATCH',
        body: JSON.stringify({ observation: note }),
      });
      showMessage('Observação atualizada.');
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

  const handleDownloadEod = async (format: 'pdf' | 'xlsx') => {
    setDownloadingFormat(format);
    setShowDownloadMenu(false);
    try {
      const d = data?.school_date || 'hoje';
      await downloadAuthenticatedFile(
        `/api/v1/reports/eod-dashboard?format=${format}`,
        format === 'pdf'
          ? `dashboard_fechamento_ces_${d}.pdf`
          : `dashboard_bi_ces_${d}.xlsx`
      );
      showMessage(
        format === 'pdf'
          ? 'Dashboard PDF do dia baixado.'
          : 'Planilha Executiva (Excel + Power BI) baixada.'
      );
    } catch (err) {
      showMessage(err instanceof Error ? err.message : 'Falha ao gerar arquivo.');
    } finally {
      setDownloadingFormat(null);
    }
  };

  const filteredPresent = (data?.present_students || []).filter(
    (s) =>
      s.full_name.toLowerCase().includes(presentFilter.toLowerCase()) ||
      s.grade_class.toLowerCase().includes(presentFilter.toLowerCase())
  );

  const mainDevice = data?.devices?.[0];

  return (
    <div className="space-y-8">
      {/* Toast flutuante discreto */}
      {toast && (
        <div className="fixed bottom-5 right-5 z-50 rounded-xl bg-slate-900 text-white px-4 py-2.5 text-xs font-medium shadow-lg flex items-center gap-3">
          <span>{toast}</span>
          <button
            onClick={() => setToast(null)}
            className="text-slate-400 hover:text-white"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* =================================================================== */}
      {/* 1. CABEÇALHO MINIMALISTA                                            */}
      {/* =================================================================== */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2.5 text-xs text-slate-500 font-medium">
            <span>{data ? formatDateOnlyBR(data.school_date) : 'Hoje'}</span>
            <span>•</span>
            <button
              onClick={handleSyncReader}
              disabled={syncing}
              className="inline-flex items-center gap-1.5 hover:text-slate-900 transition-colors"
              title="Clique para sincronizar manualmente com o leitor"
            >
              <span
                className={`h-2 w-2 rounded-full ${
                  mainDevice?.is_online ? 'bg-emerald-500' : 'bg-slate-300'
                }`}
              />
              <span>{mainDevice?.name || 'Leitor Principal'}</span>
              <RefreshCw
                className={`h-3 w-3 text-slate-400 ${syncing ? 'animate-spin' : ''}`}
              />
            </button>
          </div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900 mt-1">
            Portaria do Dia
          </h1>
        </div>

        {/* Botão Elegante de Fechamento do Dia */}
        <div className="relative">
          <button
            onClick={() => setShowDownloadMenu((v) => !v)}
            disabled={downloadingFormat !== null}
            className="inline-flex items-center gap-2 rounded-xl bg-ces-green px-4 py-2.5 text-sm font-semibold text-white shadow-xs hover:bg-ces-greenDark transition-colors"
          >
            <Download className="h-4 w-4" />
            <span>
              {downloadingFormat
                ? 'Gerando fechamento...'
                : 'Baixar Dashboard do Dia'}
            </span>
          </button>

          {showDownloadMenu && (
            <div className="absolute right-0 mt-2 w-72 rounded-2xl bg-white shadow-xl border border-slate-200/80 p-1.5 z-40">
              <button
                onClick={() => handleDownloadEod('pdf')}
                className="w-full flex items-start gap-3 rounded-xl p-3 text-left hover:bg-slate-50 transition-colors"
              >
                <FileText className="h-4 w-4 text-ces-green mt-0.5 shrink-0" />
                <div>
                  <p className="text-xs font-semibold text-slate-900">
                    Dashboard Executivo (.PDF)
                  </p>
                  <p className="text-[11px] text-slate-500 mt-0.5">
                    Pronto para diretoria/impressão A4 com gráficos e resumo por turma.
                  </p>
                </div>
              </button>

              <button
                onClick={() => handleDownloadEod('xlsx')}
                className="w-full flex items-start gap-3 rounded-xl p-3 text-left hover:bg-slate-50 transition-colors"
              >
                <FileSpreadsheet className="h-4 w-4 text-emerald-600 mt-0.5 shrink-0" />
                <div>
                  <p className="text-xs font-semibold text-slate-900">
                    Excel com Gráficos + Power BI (.XLSX)
                  </p>
                  <p className="text-[11px] text-slate-500 mt-0.5">
                    Inclui aba visual com gráficos nativos e modelo estrela para Power BI.
                  </p>
                </div>
              </button>

              <div className="border-t border-slate-100 mt-1 pt-1 px-3 py-2 flex items-center justify-between">
                <span className="text-[11px] text-slate-400">Conexão ao vivo?</span>
                <Link
                  to="/analytics"
                  onClick={() => setShowDownloadMenu(false)}
                  className="text-[11px] font-semibold text-ces-green hover:underline"
                >
                  Abrir Conector Power BI →
                </Link>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* =================================================================== */}
      {/* 2. BARRA SPOTLIGHT LIMPA: ALUNO ESQUECEU O CARTÃO                   */}
      {/* =================================================================== */}
      <div className="relative">
        <div className="relative flex items-center">
          <Search className="h-4 w-4 text-slate-400 absolute left-4 pointer-events-none" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Aluno sem cartão? Digite o nome ou matrícula para registrar entrada ou saída..."
            className="w-full rounded-2xl bg-white border border-slate-200/90 pl-11 pr-28 py-3.5 text-sm text-slate-900 placeholder:text-slate-400 shadow-2xs focus:border-slate-400 focus:outline-none transition-colors"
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
              onClick={() => {
                setNewName('');
                setNewCode(`CES-${new Date().getFullYear()}-${Math.floor(100 + Math.random() * 899)}`);
                setShowNewModal(true);
              }}
              className="absolute right-3 inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs font-medium text-slate-500 hover:text-slate-900 hover:bg-slate-100 transition-colors"
            >
              <Plus className="h-3.5 w-3.5" />
              Novo aluno
            </button>
          )}
        </div>

        {/* Popover flutuante apenas quando o porteiro está digitando */}
        {query.trim() !== '' && (
          <div className="absolute left-0 right-0 mt-2 rounded-2xl bg-white border border-slate-200 shadow-xl z-30 overflow-hidden">
            {searching ? (
              <p className="px-4 py-3 text-xs text-slate-400">Buscando...</p>
            ) : results.length === 0 ? (
              <div className="px-4 py-3.5 flex items-center justify-between">
                <span className="text-xs text-slate-500">
                  Nenhum aluno encontrado para "{query}".
                </span>
                <button
                  onClick={() => {
                    setNewName(query.trim());
                    setNewCode(`CES-${new Date().getFullYear()}-${Math.floor(100 + Math.random() * 899)}`);
                    setShowNewModal(true);
                  }}
                  className="text-xs font-semibold text-ces-green hover:underline"
                >
                  + Cadastrar "{query.trim()}" e registrar entrada
                </button>
              </div>
            ) : (
              <div className="divide-y divide-slate-100">
                {results.map((item) => (
                  <div
                    key={item.student_id}
                    className="px-4 py-3 flex items-center justify-between gap-4 hover:bg-slate-50/80"
                  >
                    <div className="min-w-0">
                      <p className="text-sm font-semibold text-slate-900 truncate">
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
                      className={`inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold text-white shrink-0 transition-colors ${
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
            )}
          </div>
        )}
      </div>

      {/* Aviso sutil de cartão novo não vinculado (só aparece se houver) */}
      {data && data.unresolved_unknown_cards.length > 0 && (
        <div className="rounded-2xl bg-amber-50/70 border border-amber-200/70 px-4 py-3 flex items-center justify-between gap-4 text-xs">
          <span className="text-amber-900">
            Cartão recém-encostado sem aluno associado:{' '}
            <strong className="font-mono">
              {data.unresolved_unknown_cards[0].card_uid}
            </strong>
          </span>
          <Link
            to="/alunos"
            className="font-semibold text-amber-900 underline hover:no-underline shrink-0"
          >
            Vincular aluno
          </Link>
        </div>
      )}

      {/* =================================================================== */}
      {/* 3. QUATRO INDICADORES SERENOS E LIMPOS                              */}
      {/* =================================================================== */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-white rounded-2xl border border-slate-200/75 p-5">
          <p className="text-xs font-medium text-slate-500">Na escola agora</p>
          <p className="mt-2 text-3xl font-semibold tracking-tight text-slate-900">
            {data?.currently_inside_count ?? 0}
          </p>
          <p className="mt-1 text-xs text-slate-400">
            de {data?.total_active_students ?? 0} matriculados
          </p>
        </div>

        <div className="bg-white rounded-2xl border border-slate-200/75 p-5">
          <p className="text-xs font-medium text-slate-500">Presença hoje</p>
          <p className="mt-2 text-3xl font-semibold tracking-tight text-slate-900">
            {data?.attendance_rate_today ?? 0}%
          </p>
          <p className="mt-1 text-xs text-slate-400">
            média 7 dias: {data?.avg_attendance_rate_7d ?? 0}%
          </p>
        </div>

        <div className="bg-white rounded-2xl border border-slate-200/75 p-5">
          <p className="text-xs font-medium text-slate-500">Entradas</p>
          <p className="mt-2 text-3xl font-semibold tracking-tight text-slate-900">
            {data?.entries_today ?? 0}
          </p>
          <p className="mt-1 text-xs text-slate-400">
            {data?.manual_forgot_card_today ?? 0} sem cartão
          </p>
        </div>

        <div className="bg-white rounded-2xl border border-slate-200/75 p-5">
          <p className="text-xs font-medium text-slate-500">Saídas</p>
          <p className="mt-2 text-3xl font-semibold tracking-tight text-slate-900">
            {data?.exits_today ?? 0}
          </p>
          <p className="mt-1 text-xs text-slate-400">
            {data?.blocked_early_exits_today ?? 0} enganos protegidos
          </p>
        </div>
      </div>

      {/* =================================================================== */}
      {/* 4. ÁREA PRINCIPAL ÚNICA COM CONTROLE SEGMENTADO (SEM POLUIÇÃO)      */}
      {/* =================================================================== */}
      <section className="bg-white rounded-2xl border border-slate-200/75 overflow-hidden">
        <div className="px-5 py-4 border-b border-slate-100 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          {/* Segmented Control */}
          <div className="inline-flex rounded-xl bg-slate-100/90 p-1 self-start">
            <button
              onClick={() => setActiveTab('feed')}
              className={`rounded-lg px-3.5 py-1.5 text-xs font-semibold transition-all ${
                activeTab === 'feed'
                  ? 'bg-white text-slate-900 shadow-2xs'
                  : 'text-slate-500 hover:text-slate-900'
              }`}
            >
              Passagens recentes ({data?.recent_events.length ?? 0})
            </button>
            <button
              onClick={() => setActiveTab('present')}
              className={`rounded-lg px-3.5 py-1.5 text-xs font-semibold transition-all ${
                activeTab === 'present'
                  ? 'bg-white text-slate-900 shadow-2xs'
                  : 'text-slate-500 hover:text-slate-900'
              }`}
            >
              Presentes agora ({data?.currently_inside_count ?? 0})
            </button>
            <button
              onClick={() => setActiveTab('notes')}
              className={`rounded-lg px-3.5 py-1.5 text-xs font-semibold transition-all ${
                activeTab === 'notes'
                  ? 'bg-white text-slate-900 shadow-2xs'
                  : 'text-slate-500 hover:text-slate-900'
              }`}
            >
              Observações ({data?.observations.length ?? 0})
            </button>
          </div>

          {activeTab === 'present' && (
            <input
              type="text"
              value={presentFilter}
              onChange={(e) => setPresentFilter(e.target.value)}
              placeholder="Filtrar por nome ou turma..."
              className="rounded-xl border border-slate-200 px-3 py-1.5 text-xs text-slate-800 focus:border-slate-400 focus:outline-none sm:w-56"
            />
          )}
        </div>

        {/* ABA 1: PASSAGENS RECENTES */}
        {activeTab === 'feed' && (
          <div className="overflow-x-auto">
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
                {!data || data.recent_events.length === 0 ? (
                  <tr>
                    <td
                      colSpan={5}
                      className="py-14 text-center text-sm text-slate-400"
                    >
                      Nenhuma passagem registrada hoje até o momento.
                    </td>
                  </tr>
                ) : (
                  data.recent_events.map((ev) => (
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
                        <div className="inline-flex items-center gap-2 opacity-80 group-hover:opacity-100">
                          {ev.event_type === 'BLOCKED_EARLY_EXIT' &&
                            !ev.is_ignored && (
                              <button
                                disabled={actingId === ev.id}
                                onClick={() => handleConfirmEarlyExit(ev)}
                                className="text-xs font-medium text-sky-700 hover:underline"
                              >
                                Liberar saída
                              </button>
                            )}

                          <button
                            disabled={actingId === ev.id}
                            onClick={() => handleEditObservation(ev)}
                            title="Observação"
                            className="p-1 text-slate-400 hover:text-slate-700 rounded"
                          >
                            <MessageSquare className="h-3.5 w-3.5" />
                          </button>

                          {ev.student_id && (
                            <button
                              disabled={actingId === ev.id}
                              onClick={() => handleToggleIgnore(ev)}
                              className="inline-flex items-center gap-1 text-xs font-medium text-slate-400 hover:text-rose-600 transition-colors"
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
                  ))
                )}
              </tbody>
            </table>
          </div>
        )}

        {/* ABA 2: PRESENTES AGORA */}
        {activeTab === 'present' && (
          <div className="divide-y divide-slate-100">
            {filteredPresent.length === 0 ? (
              <p className="py-14 text-center text-sm text-slate-400">
                Nenhum aluno presente na escola neste momento.
              </p>
            ) : (
              filteredPresent.map((st) => (
                <div
                  key={st.student_id}
                  className="px-5 py-3.5 flex items-center justify-between gap-4 hover:bg-slate-50/60"
                >
                  <div>
                    <p className="text-sm font-medium text-slate-900">
                      {st.full_name}
                    </p>
                    <p className="text-xs text-slate-400">
                      {st.grade_class} • Entrada às{' '}
                      {formatTimeBR(st.entered_at).slice(0, 5)}
                    </p>
                  </div>
                  <button
                    onClick={() =>
                      handleManualPass(st.student_id, st.full_name, 'EXIT')
                    }
                    className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-600 hover:border-slate-300 hover:text-slate-900 transition-colors"
                  >
                    Registrar saída
                  </button>
                </div>
              ))
            )}
          </div>
        )}

        {/* ABA 3: OBSERVAÇÕES DO DIA */}
        {activeTab === 'notes' && (
          <div className="divide-y divide-slate-100">
            {!data || data.observations.length === 0 ? (
              <p className="py-14 text-center text-sm text-slate-400">
                Nenhuma observação ou ocorrência registrada hoje.
              </p>
            ) : (
              data.observations.map((obs, idx) => (
                <div key={idx} className="px-5 py-4">
                  <div className="flex items-center justify-between text-xs text-slate-400">
                    <span>{obs.category}</span>
                    {obs.occurred_at && (
                      <span className="font-mono">
                        {formatTimeBR(obs.occurred_at).slice(0, 5)}
                      </span>
                    )}
                  </div>
                  <p className="text-sm font-medium text-slate-900 mt-0.5">
                    {obs.title}
                  </p>
                  <p className="text-xs text-slate-500 mt-0.5">{obs.detail}</p>
                </div>
              ))
            )}
          </div>
        )}
      </section>

      {/* Modal Minimalista: Novo Aluno na Portaria */}
      {showNewModal && (
        <div className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-md w-full p-6 shadow-xl border border-slate-100">
            <div className="flex items-center justify-between">
              <h3 className="text-base font-semibold text-slate-900">
                Novo aluno sem cartão
              </h3>
              <button
                onClick={() => setShowNewModal(false)}
                className="text-slate-400 hover:text-slate-700"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <p className="text-xs text-slate-500 mt-1">
              Cadastra o aluno e já registra a entrada de hoje.
            </p>

            <form onSubmit={handleQuickCreateStudent} className="mt-4 space-y-3.5">
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">
                  Nome completo
                </label>
                <input
                  type="text"
                  required
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  className="w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm focus:border-slate-400 focus:outline-none"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">
                    Matrícula
                  </label>
                  <input
                    type="text"
                    required
                    value={newCode}
                    onChange={(e) => setNewCode(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm font-mono focus:border-slate-400 focus:outline-none"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">
                    Turma
                  </label>
                  <select
                    value={newClass}
                    onChange={(e) => setNewClass(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm bg-white focus:border-slate-400 focus:outline-none"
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

              <div className="flex justify-end gap-2 pt-3">
                <button
                  type="button"
                  onClick={() => setShowNewModal(false)}
                  className="rounded-xl px-4 py-2 text-xs font-medium text-slate-600 hover:bg-slate-100"
                >
                  Cancelar
                </button>
                <button
                  type="submit"
                  disabled={savingNew}
                  className="rounded-xl bg-ces-green px-4 py-2 text-xs font-semibold text-white hover:bg-ces-greenDark disabled:opacity-50"
                >
                  {savingNew ? 'Salvando...' : 'Cadastrar e registrar entrada'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}

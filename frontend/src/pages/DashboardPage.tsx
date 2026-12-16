import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Users,
  ArrowDownLeft,
  ArrowUpRight,
  RefreshCw,
  Wifi,
  WifiOff,
  AlertTriangle,
  Clock,
  CheckCircle2,
  UserPlus,
  Search,
  Sparkles,
  TrendingUp,
  BarChart3,
  ShieldAlert,
  Undo2,
  RotateCcw,
  MessageSquareText,
  IdCard,
  PlusCircle,
} from 'lucide-react';
import {
  apiRequest,
  formatDateOnlyBR,
  formatDateTimeBR,
  formatTimeBR,
} from '../lib/api';
import {
  AccessEventItem,
  DashboardSummary,
  ForgotCardStudentLookup,
  Student,
} from '../types';
import { EventBadge } from '../components/EventBadge';

export function DashboardPage() {
  const [data, setData] = useState<DashboardSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [syncingDeviceId, setSyncingDeviceId] = useState<number | null>(null);
  const [actingEventId, setActingEventId] = useState<number | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [presentSearch, setPresentSearch] = useState('');

  // =========================================================================
  // Barra Rápida "Aluno Esqueceu o Cartão?" (Busca por Nome / Matrícula + Cadastro Rápido)
  // =========================================================================
  const [forgotQuery, setForgotQuery] = useState('');
  const [forgotResults, setForgotResults] = useState<ForgotCardStudentLookup[]>([]);
  const [forgotReason, setForgotReason] = useState('Esqueceu o cartão RFID em casa');
  const [searchingForgot, setSearchingForgot] = useState(false);
  const [registeringStudentId, setRegisteringStudentId] = useState<number | null>(null);

  // Cadastro rápido de aluno que chegou na portaria sem cartão e ainda não estava no sistema
  const [showQuickNewStudentModal, setShowQuickNewStudentModal] = useState(false);
  const [newStName, setNewStName] = useState('');
  const [newStEnrollment, setNewStEnrollment] = useState('');
  const [newStClass, setNewStClass] = useState('6º Ano A');
  const [newStReason, setNewStReason] = useState('Primeiro acesso sem cartão (cadastrado na portaria)');
  const [savingQuickStudent, setSavingQuickStudent] = useState(false);

  const loadDashboard = useCallback(async () => {
    try {
      const summary = await apiRequest<DashboardSummary>('/api/v1/dashboard/today');
      setData(summary);
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadDashboard();
    const timer = setInterval(loadDashboard, 5000);
    return () => clearInterval(timer);
  }, [loadDashboard]);

  // Busca instantânea conforme o porteiro digita o nome do aluno sem cartão
  useEffect(() => {
    const trimmed = forgotQuery.trim();
    if (!trimmed) {
      setForgotResults([]);
      return;
    }
    const handle = setTimeout(async () => {
      setSearchingForgot(true);
      try {
        const res = await apiRequest<ForgotCardStudentLookup[]>(
          `/api/v1/portaria/quick-lookup?q=${encodeURIComponent(trimmed)}&limit=6`
        );
        setForgotResults(res);
      } catch (err) {
        console.error(err);
      } finally {
        setSearchingForgot(false);
      }
    }, 180);
    return () => clearTimeout(handle);
  }, [forgotQuery]);

  const handleQuickForgotCardPass = async (
    item: ForgotCardStudentLookup,
    direction?: 'ENTRY' | 'EXIT'
  ) => {
    setRegisteringStudentId(item.student_id);
    try {
      await apiRequest('/api/v1/events/manual', {
        method: 'POST',
        body: JSON.stringify({
          student_id: item.student_id,
          forced_direction: direction || item.suggested_action,
          reason: forgotReason.trim() || 'Esqueceu o cartão RFID em casa',
        }),
      });
      const actionLabel =
        (direction || item.suggested_action) === 'ENTRY' ? 'ENTRADA' : 'SAÍDA';
      setFeedback(
        `${actionLabel} nominal registrada para ${item.full_name} (${item.grade_class}).`
      );
      setForgotQuery('');
      setForgotResults([]);
      await loadDashboard();
    } catch (err) {
      setFeedback(
        err instanceof Error ? err.message : 'Erro ao registrar passagem sem cartão.'
      );
    } finally {
      setRegisteringStudentId(null);
    }
  };

  const handleQuickRegisterNewStudentAndPass = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingQuickStudent(true);
    try {
      const created = await apiRequest<Student>('/api/v1/students', {
        method: 'POST',
        body: JSON.stringify({
          full_name: newStName.trim(),
          enrollment_code: newStEnrollment.trim(),
          grade_class: newStClass.trim(),
          card_uid: null,
          is_active: true,
        }),
      });
      await apiRequest('/api/v1/events/manual', {
        method: 'POST',
        body: JSON.stringify({
          student_id: created.id,
          forced_direction: 'ENTRY',
          reason: newStReason.trim() || 'Cadastrado na portaria sem cartão',
        }),
      });
      setShowQuickNewStudentModal(false);
      setNewStName('');
      setNewStEnrollment('');
      setForgotQuery('');
      setFeedback(
        `Aluno ${created.full_name} cadastrado e ENTRADA registrada imediatamente!`
      );
      await loadDashboard();
    } catch (err) {
      setFeedback(
        err instanceof Error ? err.message : 'Erro ao cadastrar aluno na portaria.'
      );
    } finally {
      setSavingQuickStudent(false);
    }
  };

  // =========================================================================
  // Botão de 1 Clique: Ignorar leitura por engano / Restaurar / Forçar Saída Real
  // =========================================================================
  const handleToggleIgnoreEvent = async (ev: AccessEventItem) => {
    setActingEventId(ev.id);
    try {
      const nextIgnored = !ev.is_ignored;
      await apiRequest(`/api/v1/events/${ev.id}/operator-action`, {
        method: 'PATCH',
        body: JSON.stringify({
          is_ignored: nextIgnored,
          observation: nextIgnored
            ? 'Leitura ignorada pela portaria (passagem por engano)'
            : 'Leitura restaurada pela portaria',
        }),
      });
      setFeedback(
        nextIgnored
          ? `Leitura das ${formatTimeBR(ev.occurred_at)} ignorada e dia do aluno recalculado!`
          : `Leitura das ${formatTimeBR(ev.occurred_at)} restaurada e dia recalculado!`
      );
      await loadDashboard();
    } catch (err) {
      setFeedback(
        err instanceof Error ? err.message : 'Falha ao atualizar leitura.'
      );
    } finally {
      setActingEventId(null);
    }
  };

  const handleForceAllowEarlyExit = async (ev: AccessEventItem) => {
    setActingEventId(ev.id);
    try {
      await apiRequest(`/api/v1/events/${ev.id}/operator-action`, {
        method: 'PATCH',
        body: JSON.stringify({
          forced_direction: 'EXIT',
          observation: 'Saída precoce confirmada manualmente pela portaria',
        }),
      });
      setFeedback(
        `Saída precoce de ${ev.student_name || ev.card_uid} confirmada com sucesso.`
      );
      await loadDashboard();
    } catch (err) {
      setFeedback(
        err instanceof Error ? err.message : 'Falha ao liberar saída.'
      );
    } finally {
      setActingEventId(null);
    }
  };

  const handleAddNoteToEvent = async (ev: AccessEventItem) => {
    const note = window.prompt(
      `Observação para a passagem de ${ev.student_name || ev.card_uid} às ${formatTimeBR(
        ev.occurred_at
      )}:`,
      ev.observation || ''
    );
    if (note === null) return;
    setActingEventId(ev.id);
    try {
      await apiRequest(`/api/v1/events/${ev.id}/operator-action`, {
        method: 'PATCH',
        body: JSON.stringify({ observation: note }),
      });
      setFeedback('Observação salva no registro de movimentação.');
      await loadDashboard();
    } finally {
      setActingEventId(null);
    }
  };

  const handleSyncDevice = async (deviceId: number) => {
    setSyncingDeviceId(deviceId);
    setFeedback(null);
    try {
      const res = await apiRequest<{ message: string }>(
        `/api/v1/devices/${deviceId}/sync`,
        { method: 'POST' }
      );
      setFeedback(res.message);
      await loadDashboard();
    } catch (err) {
      setFeedback(
        err instanceof Error ? err.message : 'Erro ao sincronizar leitor.'
      );
    } finally {
      setSyncingDeviceId(null);
    }
  };

  const filteredPresent = (data?.present_students || []).filter(
    (st) =>
      st.full_name.toLowerCase().includes(presentSearch.toLowerCase()) ||
      st.grade_class.toLowerCase().includes(presentSearch.toLowerCase()) ||
      st.enrollment_code.toLowerCase().includes(presentSearch.toLowerCase())
  );

  const maxHourlyVal = Math.max(
    1,
    ...(data?.hourly_flow || []).flatMap((h) => [h.entries, h.exits])
  );

  return (
    <div className="space-y-6">
      {/* Top Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <div className="inline-flex items-center gap-2 text-xs font-bold text-ces-green bg-ces-greenLight px-3 py-1 rounded-full">
            <span className="h-2 w-2 rounded-full bg-ces-green animate-ping" />
            Portaria Inteligente CES • Tempo Real (bloqueio anti-engano:{' '}
            {data?.entry_exit_lock_minutes ?? 20} min)
          </div>
          <h2 className="mt-2 text-2xl font-extrabold text-slate-900">
            Visão Executiva & Operacional —{' '}
            {data ? formatDateOnlyBR(data.school_date) : 'Carregando...'}
          </h2>
          <p className="text-sm text-slate-500">
            Controle de presença, gráficos de fluxo, observações pedagógicas e registro rápido sem cartão.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {data?.devices && data.devices.length > 0 && (
            <button
              onClick={() => handleSyncDevice(data.devices[0].id)}
              disabled={syncingDeviceId === data.devices[0].id}
              className="inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-xs font-bold text-slate-700 hover:bg-slate-50 transition-colors shadow-sm"
            >
              {data.devices[0].is_online ? (
                <Wifi className="h-4 w-4 text-emerald-600" />
              ) : (
                <WifiOff className="h-4 w-4 text-slate-400" />
              )}
              <span>
                {syncingDeviceId === data.devices[0].id
                  ? 'Sincronizando...'
                  : 'Sincronizar Leitor'}
              </span>
            </button>
          )}

          <button
            onClick={loadDashboard}
            className="inline-flex items-center gap-2 rounded-xl bg-ces-green px-4 py-2.5 text-xs font-bold text-white hover:bg-ces-greenDark transition-colors shadow-sm shadow-ces-green/20"
          >
            <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
            Atualizar
          </button>
        </div>
      </div>

      {feedback && (
        <div className="rounded-2xl bg-ces-greenLight border border-ces-green/25 px-4 py-3 text-xs font-semibold text-ces-greenDark flex items-center justify-between">
          <div className="flex items-center gap-2">
            <CheckCircle2 className="h-4 w-4 text-ces-green shrink-0" />
            <span>{feedback}</span>
          </div>
          <button
            onClick={() => setFeedback(null)}
            className="text-slate-500 hover:text-slate-800 font-bold"
          >
            ✕
          </button>
        </div>
      )}

      {/* ===================================================================== */}
      {/* BARRA RÁPIDA: ALUNO ESQUECEU O CARTÃO? (Busca por Nome / Cadastro)    */}
      {/* ===================================================================== */}
      <section className="bg-gradient-to-r from-ces-greenDark via-ces-green to-emerald-700 rounded-3xl p-5 text-white shadow-lg shadow-ces-green/15">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
          <div className="max-w-md">
            <div className="inline-flex items-center gap-1.5 rounded-full bg-white/15 px-2.5 py-0.5 text-[11px] font-bold text-ces-yellow">
              <IdCard className="h-3.5 w-3.5" />
              Acesso Nominal Rápido (Sem Cartão)
            </div>
            <h3 className="text-base font-extrabold mt-1">
              Aluno esqueceu o cartão RFID em casa?
            </h3>
            <p className="text-xs text-emerald-100 mt-0.5">
              Digite o nome ou matrícula abaixo para registrar Entrada/Saída em 1 clique com observação, ou cadastre um novo aluno na hora.
            </p>
          </div>

          <div className="flex-1 flex flex-col sm:flex-row gap-2.5">
            <div className="relative flex-1">
              <Search className="h-4 w-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={forgotQuery}
                onChange={(e) => setForgotQuery(e.target.value)}
                placeholder="Digite o nome, matrícula ou turma do aluno..."
                className="w-full rounded-xl bg-white pl-10 pr-4 py-2.5 text-sm font-semibold text-slate-900 placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-ces-amber"
              />
            </div>

            <input
              type="text"
              value={forgotReason}
              onChange={(e) => setForgotReason(e.target.value)}
              placeholder="Observação (ex: Esqueceu cartão)"
              className="sm:w-56 rounded-xl bg-white/15 border border-white/25 px-3 py-2.5 text-xs font-medium text-white placeholder:text-emerald-200 focus:bg-white/20 focus:outline-none"
            />

            <button
              type="button"
              onClick={() => {
                setNewStName(forgotQuery.trim());
                setNewStEnrollment(`CES-${new Date().getFullYear()}-${Math.floor(100 + Math.random() * 899)}`);
                setShowQuickNewStudentModal(true);
              }}
              className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-ces-amber px-3.5 py-2.5 text-xs font-extrabold text-slate-950 hover:bg-amber-400 transition-colors shrink-0"
            >
              <PlusCircle className="h-4 w-4" />
              Cadastrar Aluno na Hora
            </button>
          </div>
        </div>

        {/* Resultados instantâneos da busca nominal */}
        {forgotQuery.trim() !== '' && (
          <div className="mt-4 bg-white rounded-2xl p-3 text-slate-900 shadow-md">
            {searchingForgot ? (
              <p className="text-xs text-slate-500 px-2 py-1">Buscando aluno...</p>
            ) : forgotResults.length === 0 ? (
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 px-2 py-1.5">
                <p className="text-xs text-slate-600">
                  Nenhum aluno ativo encontrado para <strong>"{forgotQuery}"</strong>.
                </p>
                <button
                  type="button"
                  onClick={() => {
                    setNewStName(forgotQuery.trim());
                    setNewStEnrollment(`CES-${new Date().getFullYear()}-${Math.floor(100 + Math.random() * 899)}`);
                    setShowQuickNewStudentModal(true);
                  }}
                  className="inline-flex items-center gap-1 text-xs font-extrabold text-ces-green hover:underline"
                >
                  <UserPlus className="h-3.5 w-3.5" />
                  Cadastrar "{forgotQuery.trim()}" agora e registrar Entrada →
                </button>
              </div>
            ) : (
              <div className="divide-y divide-slate-100">
                {forgotResults.map((item) => (
                  <div
                    key={item.student_id}
                    className="py-2.5 px-2 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
                  >
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-extrabold text-sm text-slate-900">
                          {item.full_name}
                        </span>
                        <span className="rounded-md bg-ces-greenLight text-ces-greenDark px-2 py-0.5 text-[11px] font-bold">
                          {item.grade_class}
                        </span>
                        <span className="font-mono text-xs text-slate-500">
                          {item.enrollment_code}
                        </span>
                        {!item.has_card && (
                          <span className="rounded bg-amber-100 text-amber-800 px-1.5 py-0.5 text-[10px] font-bold">
                            Ainda sem crachá vinculado
                          </span>
                        )}
                        {item.forgot_card_count_30d > 0 && (
                          <span className="rounded bg-slate-100 text-slate-600 px-1.5 py-0.5 text-[10px] font-bold">
                            {item.forgot_card_count_30d}x sem cartão (30d)
                          </span>
                        )}
                      </div>
                      <p className="text-[11px] text-slate-500 mt-0.5">
                        Status hoje:{' '}
                        {item.currently_inside ? (
                          <strong className="text-emerald-700">
                            Presente na escola (último registro às{' '}
                            {formatTimeBR(item.last_event_at).slice(0, 5)})
                          </strong>
                        ) : (
                          <strong className="text-slate-700">Fora da escola</strong>
                        )}
                      </p>
                    </div>

                    <div className="flex items-center gap-2 shrink-0">
                      <button
                        disabled={registeringStudentId === item.student_id}
                        onClick={() => handleQuickForgotCardPass(item)}
                        className={`inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-extrabold text-white shadow-xs transition-colors ${
                          item.suggested_action === 'ENTRY'
                            ? 'bg-emerald-600 hover:bg-emerald-700'
                            : 'bg-sky-600 hover:bg-sky-700'
                        }`}
                      >
                        {item.suggested_action === 'ENTRY' ? (
                          <>
                            <ArrowDownLeft className="h-3.5 w-3.5" />
                            Registrar ENTRADA
                          </>
                        ) : (
                          <>
                            <ArrowUpRight className="h-3.5 w-3.5" />
                            Registrar SAÍDA
                          </>
                        )}
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </section>

      {/* Alerta de Cartões Desconhecidos Recentes */}
      {data && data.unresolved_unknown_cards.length > 0 && (
        <div className="rounded-2xl bg-ces-amberLight border border-ces-amber/40 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-start gap-3">
            <AlertTriangle className="h-5 w-5 text-ces-amberDark shrink-0 mt-0.5" />
            <div>
              <h3 className="text-sm font-bold text-slate-900">
                {data.unresolved_unknown_cards.length} cartão(ões) RFID recém-lido(s) aguardando vínculo
              </h3>
              <p className="text-xs text-slate-700 mt-0.5">
                Último UID capturado:{' '}
                <code className="font-mono font-bold bg-white px-1.5 py-0.5 rounded border border-amber-200">
                  {data.unresolved_unknown_cards[0].card_uid}
                </code>{' '}
                às {formatTimeBR(data.unresolved_unknown_cards[0].last_seen_at)}.
              </p>
            </div>
          </div>
          <Link
            to="/alunos"
            className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-ces-amber px-3.5 py-2 text-xs font-bold text-slate-950 hover:bg-ces-amberDark hover:text-white transition-colors shrink-0"
          >
            Vincular a um Aluno
          </Link>
        </div>
      )}

      {/* ===================================================================== */}
      {/* KPI CARDS EXECUTIVOS                                                  */}
      {/* ===================================================================== */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <div className="bg-white rounded-2xl border border-slate-200/80 p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold uppercase tracking-wider text-slate-500">
              Presentes Agora
            </span>
            <div className="h-9 w-9 rounded-xl bg-ces-greenLight text-ces-green flex items-center justify-center">
              <Users className="h-5 w-5" />
            </div>
          </div>
          <div className="mt-3 flex items-baseline gap-2">
            <p className="text-3xl font-extrabold text-slate-900">
              {data?.currently_inside_count ?? 0}
            </p>
            <span className="text-xs font-bold text-ces-green bg-ces-greenLight px-2 py-0.5 rounded-full">
              {data?.attendance_rate_today ?? 0}% presença hoje
            </span>
          </div>
          <p className="mt-1.5 text-xs text-slate-500">
            {data?.unique_students_attended_today ?? 0} de {data?.total_active_students ?? 0} alunos ativos compareceram
          </p>
        </div>

        <div className="bg-white rounded-2xl border border-slate-200/80 p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold uppercase tracking-wider text-slate-500">
              Presença Média (7 Dias)
            </span>
            <div className="h-9 w-9 rounded-xl bg-amber-50 text-ces-amberDark flex items-center justify-center">
              <TrendingUp className="h-5 w-5" />
            </div>
          </div>
          <div className="mt-3 flex items-baseline gap-2">
            <p className="text-3xl font-extrabold text-slate-900">
              {data?.avg_attendance_rate_7d ?? 0}%
            </p>
            <span className="text-xs text-slate-500 font-semibold">
              permanência ~{data?.avg_dwell_minutes_today ?? 0} min
            </span>
          </div>
          <p className="mt-1.5 text-xs text-slate-500">
            Pico de chegada: <strong>{data?.peak_entry_hour || '—'}</strong>
          </p>
        </div>

        <div className="bg-white rounded-2xl border border-slate-200/80 p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold uppercase tracking-wider text-slate-500">
              Entradas / Saídas Hoje
            </span>
            <div className="h-9 w-9 rounded-xl bg-emerald-50 text-emerald-600 flex items-center justify-center">
              <BarChart3 className="h-5 w-5" />
            </div>
          </div>
          <div className="mt-3 flex items-baseline gap-3">
            <p className="text-3xl font-extrabold text-emerald-700">
              {data?.entries_today ?? 0}{' '}
              <span className="text-sm font-bold text-slate-400">/</span>{' '}
              <span className="text-sky-700">{data?.exits_today ?? 0}</span>
            </p>
          </div>
          <p className="mt-1.5 text-xs text-slate-500">
            {data?.manual_forgot_card_today ?? 0} passagem(ns) nominal sem cartão •{' '}
            {data?.offline_synced_today ?? 0} offline
          </p>
        </div>

        <div className="bg-white rounded-2xl border border-slate-200/80 p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold uppercase tracking-wider text-slate-500">
              Proteção Anti-Engano
            </span>
            <div className="h-9 w-9 rounded-xl bg-purple-50 text-purple-700 flex items-center justify-center">
              <ShieldAlert className="h-5 w-5" />
            </div>
          </div>
          <p className="mt-3 text-3xl font-extrabold text-slate-900">
            {(data?.blocked_early_exits_today ?? 0) +
              (data?.duplicates_today ?? 0) +
              (data?.ignored_by_operator_today ?? 0)}
          </p>
          <p className="mt-1.5 text-xs text-slate-500">
            {data?.blocked_early_exits_today ?? 0} saídas precoces bloqueadas •{' '}
            {data?.duplicates_today ?? 0} ruídos • {data?.ignored_by_operator_today ?? 0} desfeitas
          </p>
        </div>
      </div>

      {/* ===================================================================== */}
      {/* GRÁFICOS PROFISSIONAIS & COMPARATIVO POR TURMA                        */}
      {/* ===================================================================== */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Gráfico 1: Fluxo Horário de Entradas vs Saídas */}
        <section className="lg:col-span-7 bg-white rounded-2xl border border-slate-200/80 p-5 shadow-sm flex flex-col justify-between">
          <div>
            <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
              <div>
                <h3 className="text-base font-extrabold text-slate-900">
                  Fluxo de Movimentação por Horário
                </h3>
                <p className="text-xs text-slate-500">
                  Distribuição das leituras válidas de Entrada e Saída ao longo do dia
                </p>
              </div>
              <div className="flex items-center gap-3 text-xs font-bold">
                <span className="inline-flex items-center gap-1.5 text-emerald-700">
                  <span className="h-2.5 w-2.5 rounded-xs bg-ces-green" /> Entradas
                </span>
                <span className="inline-flex items-center gap-1.5 text-sky-700">
                  <span className="h-2.5 w-2.5 rounded-xs bg-sky-500" /> Saídas
                </span>
              </div>
            </div>

            {/* Gráfico de Barras Responsivo */}
            <div className="h-48 flex items-end gap-1.5 sm:gap-2.5 pt-6 pb-2 px-1 border-b border-slate-100">
              {(data?.hourly_flow || []).map((pt) => {
                const entryPct = Math.round((pt.entries / maxHourlyVal) * 100);
                const exitPct = Math.round((pt.exits / maxHourlyVal) * 100);
                return (
                  <div
                    key={pt.hour_label}
                    className="flex-1 flex flex-col items-center group"
                    title={`${pt.hour_label}: ${pt.entries} entrada(s), ${pt.exits} saída(s)`}
                  >
                    <div className="w-full h-36 flex items-end justify-center gap-0.5 sm:gap-1">
                      <div
                        style={{ height: `${pt.entries > 0 ? Math.max(entryPct, 8) : 2}%` }}
                        className={`w-2 sm:w-3 rounded-t transition-all ${
                          pt.entries > 0
                            ? 'bg-ces-green group-hover:bg-ces-greenDark'
                            : 'bg-slate-100'
                        }`}
                      />
                      <div
                        style={{ height: `${pt.exits > 0 ? Math.max(exitPct, 8) : 2}%` }}
                        className={`w-2 sm:w-3 rounded-t transition-all ${
                          pt.exits > 0
                            ? 'bg-sky-500 group-hover:bg-sky-600'
                            : 'bg-slate-100'
                        }`}
                      />
                    </div>
                    <span className="mt-1.5 text-[10px] font-bold text-slate-500">
                      {pt.hour_label}
                    </span>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Mini Tendência dos Últimos 7 Dias */}
          <div className="mt-4 pt-3 border-t border-slate-100">
            <div className="flex items-center justify-between mb-2">
              <span className="text-xs font-extrabold text-slate-700">
                Histórico de Presença (Últimos 7 Dias)
              </span>
              <span className="text-[11px] font-bold text-ces-greenDark">
                Média: {data?.avg_attendance_rate_7d ?? 0}%
              </span>
            </div>
            <div className="grid grid-cols-7 gap-2">
              {(data?.daily_trend || []).map((d) => (
                <div
                  key={d.school_date}
                  className="rounded-xl bg-slate-50 border border-slate-200/60 p-2 text-center"
                >
                  <p className="text-[10px] font-bold text-slate-500">{d.label}</p>
                  <p className="text-xs font-extrabold text-slate-900 mt-0.5">
                    {d.attendance_rate}%
                  </p>
                  <p className="text-[10px] text-slate-400">
                    {d.present_count} al.
                  </p>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* Gráfico 2: Taxa de Presença por Turma */}
        <section className="lg:col-span-5 bg-white rounded-2xl border border-slate-200/80 p-5 shadow-sm flex flex-col justify-between">
          <div>
            <h3 className="text-base font-extrabold text-slate-900">
              Frequência do Dia por Turma
            </h3>
            <p className="text-xs text-slate-500 mb-4">
              Comparativo de comparecimento e alunos atualmente em sala
            </p>

            <div className="space-y-3.5 max-h-72 overflow-y-auto pr-1">
              {!data || data.class_attendance.length === 0 ? (
                <p className="text-xs text-slate-400 py-6 text-center">
                  Nenhuma turma ativa cadastrada.
                </p>
              ) : (
                data.class_attendance.map((cls) => (
                  <div key={cls.grade_class} className="space-y-1">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-extrabold text-slate-800">
                        {cls.grade_class}
                      </span>
                      <span className="text-slate-600 font-semibold">
                        <strong className="text-ces-greenDark">
                          {cls.attended_today}/{cls.total_students}
                        </strong>{' '}
                        ({cls.attendance_rate}%) •{' '}
                        <span className="text-emerald-700">
                          {cls.currently_inside} agora
                        </span>
                      </span>
                    </div>
                    <div className="h-2.5 w-full rounded-full bg-slate-100 overflow-hidden">
                      <div
                        style={{ width: `${Math.min(100, cls.attendance_rate)}%` }}
                        className="h-full rounded-full bg-gradient-to-r from-ces-green to-emerald-500 transition-all duration-500"
                      />
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>

          <div className="mt-4 pt-3 border-t border-slate-100 flex items-center justify-between text-xs">
            <span className="text-slate-500">
              Precisa da planilha detalhada por turma?
            </span>
            <Link
              to="/relatorios"
              className="font-extrabold text-ces-green hover:underline"
            >
              Exportar Excel (.xlsx) →
            </Link>
          </div>
        </section>
      </div>

      {/* ===================================================================== */}
      {/* MURAL DE OBSERVAÇÕES & OCORRÊNCIAS DA PORTARIA                        */}
      {/* ===================================================================== */}
      {data && data.observations.length > 0 && (
        <section className="bg-white rounded-2xl border border-slate-200/80 p-5 shadow-sm">
          <div className="flex items-center justify-between mb-3">
            <div className="flex items-center gap-2">
              <MessageSquareText className="h-5 w-5 text-ces-amberDark" />
              <div>
                <h3 className="text-base font-extrabold text-slate-900">
                  Observações, Ocorrências & Alertas Inteligentes do Dia
                </h3>
                <p className="text-xs text-slate-500">
                  Resumo automático de esquecimentos de cartão, bloqueios anti-engano, recados da portaria e auditoria
                </p>
              </div>
            </div>
            <span className="rounded-full bg-ces-amberLight text-ces-amberDark px-2.5 py-0.5 text-xs font-extrabold">
              {data.observations.length}
            </span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
            {data.observations.map((obs, idx) => (
              <div
                key={idx}
                className={`rounded-xl p-3.5 border text-xs ${
                  obs.severity === 'warning'
                    ? 'bg-amber-50/70 border-amber-200'
                    : obs.severity === 'highlight'
                    ? 'bg-purple-50/60 border-purple-200'
                    : 'bg-slate-50 border-slate-200/80'
                }`}
              >
                <div className="flex items-center justify-between gap-2 mb-1">
                  <span className="font-extrabold uppercase tracking-wider text-[10px] text-slate-500">
                    {obs.category}
                  </span>
                  {obs.occurred_at && (
                    <span className="font-mono text-[11px] font-bold text-slate-500">
                      {formatTimeBR(obs.occurred_at).slice(0, 5)}
                    </span>
                  )}
                </div>
                <p className="font-extrabold text-slate-900">{obs.title}</p>
                <p className="text-slate-600 mt-1 leading-relaxed">{obs.detail}</p>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* ===================================================================== */}
      {/* DUAS COLUNAS OPERACIONAIS: PRESENTES AGORA & FEED COM AÇÕES 1-CLIQUE  */}
      {/* ===================================================================== */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Quem está dentro da escola no momento */}
        <section className="lg:col-span-4 bg-white rounded-2xl border border-slate-200/80 shadow-sm flex flex-col">
          <div className="p-5 border-b border-slate-100">
            <div className="flex items-center justify-between">
              <div>
                <h3 className="text-base font-extrabold text-slate-900">
                  Dentro da Escola Agora
                </h3>
                <p className="text-xs text-slate-500">
                  Clique em "Saída" se o aluno sair sem cartão
                </p>
              </div>
              <span className="rounded-full bg-ces-greenLight text-ces-greenDark text-xs font-extrabold px-3 py-1">
                {filteredPresent.length}
              </span>
            </div>

            <div className="mt-3 relative">
              <Search className="h-4 w-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={presentSearch}
                onChange={(e) => setPresentSearch(e.target.value)}
                placeholder="Filtrar presente por nome ou turma..."
                className="w-full rounded-xl border border-slate-200 bg-slate-50 pl-9 pr-3 py-2 text-xs focus:bg-white focus:border-ces-green focus:outline-none"
              />
            </div>
          </div>

          <div className="divide-y divide-slate-100 max-h-[520px] overflow-y-auto">
            {filteredPresent.length === 0 ? (
              <div className="p-8 text-center">
                <p className="text-sm font-semibold text-slate-500">
                  Nenhum aluno presente no momento.
                </p>
                <p className="text-xs text-slate-400 mt-1">
                  Passe um cartão RFID ou utilize a barra nominal acima.
                </p>
              </div>
            ) : (
              filteredPresent.map((item) => (
                <div
                  key={item.student_id}
                  className="px-4 py-3 flex items-center justify-between gap-2 hover:bg-slate-50/70"
                >
                  <div className="min-w-0">
                    <p className="text-sm font-bold text-slate-900 truncate">
                      {item.full_name}
                    </p>
                    <p className="text-xs text-slate-500">
                      <span className="font-semibold text-ces-greenDark">
                        {item.grade_class}
                      </span>{' '}
                      • {formatTimeBR(item.entered_at).slice(0, 5)} ({item.dwell_minutes}m)
                    </p>
                  </div>
                  <button
                    onClick={() =>
                      handleQuickForgotCardPass(
                        {
                          student_id: item.student_id,
                          full_name: item.full_name,
                          enrollment_code: item.enrollment_code,
                          grade_class: item.grade_class,
                          has_card: Boolean(item.card_uid),
                          currently_inside: true,
                          suggested_action: 'EXIT',
                          last_event_at: item.entered_at,
                          forgot_card_count_30d: 0,
                        },
                        'EXIT'
                      )
                    }
                    title="Registrar saída nominal sem cartão"
                    className="rounded-lg border border-sky-200 bg-sky-50 px-2.5 py-1 text-[11px] font-bold text-sky-800 hover:bg-sky-600 hover:text-white transition-colors shrink-0"
                  >
                    Saída s/ Cartão
                  </button>
                </div>
              ))
            )}
          </div>
        </section>

        {/* Feed em Tempo Real com Botão de 1 Clique para Desfazer Engano */}
        <section className="lg:col-span-8 bg-white rounded-2xl border border-slate-200/80 shadow-sm flex flex-col">
          <div className="p-5 border-b border-slate-100 flex items-center justify-between">
            <div>
              <h3 className="text-base font-extrabold text-slate-900">
                Últimas Leituras & Controle de Enganos em 1 Clique
              </h3>
              <p className="text-xs text-slate-500">
                Se um aluno passou o cartão por engano, clique em <strong>Ignorar engano</strong> para recalcular o dia na hora.
              </p>
            </div>
            <Link
              to="/relatorios"
              className="text-xs font-bold text-ces-green hover:underline shrink-0"
            >
              Relatório completo →
            </Link>
          </div>

          <div className="overflow-x-auto max-h-[520px] overflow-y-auto">
            <table className="w-full text-left border-collapse">
              <thead className="bg-slate-50 sticky top-0 text-[11px] font-bold uppercase tracking-wider text-slate-500 border-b border-slate-100">
                <tr>
                  <th className="py-3 px-4">Horário</th>
                  <th className="py-3 px-4">Status / Sentido</th>
                  <th className="py-3 px-4">Aluno / Observação</th>
                  <th className="py-3 px-4 text-right">Ações Rápidas (1 Clique)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-sm">
                {!data || data.recent_events.length === 0 ? (
                  <tr>
                    <td colSpan={4} className="py-10 px-4 text-center text-slate-400 text-xs">
                      Nenhuma leitura registrada na data de hoje ainda.
                    </td>
                  </tr>
                ) : (
                  data.recent_events.map((ev) => (
                    <tr
                      key={ev.id}
                      className={`hover:bg-slate-50/70 ${
                        ev.is_ignored ? 'opacity-60 bg-slate-50/40' : ''
                      }`}
                    >
                      <td className="py-3 px-4 whitespace-nowrap align-top">
                        <span className="font-mono text-xs font-bold text-slate-800">
                          {formatTimeBR(ev.occurred_at)}
                        </span>
                        <div className="flex flex-wrap gap-1 mt-0.5">
                          {ev.is_manual_entry && (
                            <span className="inline-block rounded bg-ces-greenLight text-ces-greenDark px-1.5 text-[10px] font-bold">
                              Sem Cartão
                            </span>
                          )}
                          {ev.is_offline_sync && (
                            <span className="inline-block rounded bg-amber-100 text-amber-800 px-1.5 text-[10px] font-bold">
                              Sync Offline
                            </span>
                          )}
                          {ev.recalculated && (
                            <span
                              title="Reclassificado automaticamente após recálculo cronológico"
                              className="inline-flex items-center gap-0.5 rounded bg-purple-100 text-purple-800 px-1.5 text-[10px] font-bold"
                            >
                              <Sparkles className="h-2.5 w-2.5" />
                              Recalculado
                            </span>
                          )}
                        </div>
                      </td>

                      <td className="py-3 px-4 whitespace-nowrap align-top">
                        <EventBadge type={ev.event_type} />
                      </td>

                      <td className="py-3 px-4 align-top">
                        {ev.student_name ? (
                          <div>
                            <p className="font-bold text-slate-900 text-xs sm:text-sm">
                              {ev.student_name}
                            </p>
                            <p className="text-xs text-slate-500">
                              {ev.grade_class} • <span className="font-mono">{ev.card_uid}</span>
                            </p>
                          </div>
                        ) : (
                          <div>
                            <span className="text-xs font-semibold text-amber-700">
                              Cartão não vinculado
                            </span>
                            <p className="font-mono text-xs text-slate-500">{ev.card_uid}</p>
                          </div>
                        )}
                        {ev.observation && (
                          <p className="mt-1 text-[11px] text-slate-600 bg-slate-100 rounded-lg px-2 py-1 inline-block">
                            Obs: {ev.observation}
                          </p>
                        )}
                      </td>

                      <td className="py-3 px-4 whitespace-nowrap text-right align-top">
                        <div className="inline-flex items-center justify-end gap-1.5">
                          {ev.event_type === 'BLOCKED_EARLY_EXIT' && !ev.is_ignored && (
                            <button
                              disabled={actingEventId === ev.id}
                              onClick={() => handleForceAllowEarlyExit(ev)}
                              title="Confirmar que o aluno realmente foi embora mais cedo"
                              className="inline-flex items-center gap-1 rounded-lg bg-sky-50 border border-sky-200 px-2.5 py-1 text-[11px] font-bold text-sky-800 hover:bg-sky-600 hover:text-white transition-colors"
                            >
                              Confirmar Saída Real
                            </button>
                          )}

                          <button
                            disabled={actingEventId === ev.id}
                            onClick={() => handleAddNoteToEvent(ev)}
                            title="Adicionar ou editar observação neste registro"
                            className="p-1.5 rounded-lg border border-slate-200 text-slate-500 hover:text-ces-greenDark hover:bg-slate-100"
                          >
                            <MessageSquareText className="h-3.5 w-3.5" />
                          </button>

                          {ev.student_id && (
                            <button
                              disabled={actingEventId === ev.id}
                              onClick={() => handleToggleIgnoreEvent(ev)}
                              className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-bold transition-colors ${
                                ev.is_ignored
                                  ? 'border-emerald-200 bg-emerald-50 text-emerald-800 hover:bg-emerald-600 hover:text-white'
                                  : 'border-rose-200 bg-rose-50/70 text-rose-700 hover:bg-rose-600 hover:text-white'
                              }`}
                            >
                              {ev.is_ignored ? (
                                <>
                                  <RotateCcw className="h-3 w-3" />
                                  Restaurar
                                </>
                              ) : (
                                <>
                                  <Undo2 className="h-3 w-3" />
                                  Ignorar engano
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
        </section>
      </div>

      {/* Modal: Cadastrar Novo Aluno na Hora (Portaria Sem Cartão) */}
      {showQuickNewStudentModal && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-md w-full p-6 shadow-xl border border-slate-100">
            <h3 className="text-lg font-extrabold text-slate-900">
              Cadastro Rápido na Portaria (Sem Cartão)
            </h3>
            <p className="text-xs text-slate-500 mt-1">
              Cadastra o aluno no sistema e já registra sua ENTRADA de hoje imediatamente. Depois a secretaria pode vincular o cartão RFID definitivo.
            </p>

            <form onSubmit={handleQuickRegisterNewStudentAndPass} className="mt-4 space-y-3.5">
              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">
                  Nome Completo do Aluno *
                </label>
                <input
                  type="text"
                  required
                  value={newStName}
                  onChange={(e) => setNewStName(e.target.value)}
                  placeholder="Ex.: Gabriel Santos"
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-ces-green focus:outline-none"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-bold text-slate-700 mb-1">
                    Matrícula / Código *
                  </label>
                  <input
                    type="text"
                    required
                    value={newStEnrollment}
                    onChange={(e) => setNewStEnrollment(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm font-mono focus:border-ces-green focus:outline-none"
                  />
                </div>
                <div>
                  <label className="block text-xs font-bold text-slate-700 mb-1">
                    Turma *
                  </label>
                  <input
                    type="text"
                    required
                    value={newStClass}
                    onChange={(e) => setNewStClass(e.target.value)}
                    placeholder="Ex.: 6º Ano A"
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-ces-green focus:outline-none"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">
                  Observação da Portaria
                </label>
                <input
                  type="text"
                  value={newStReason}
                  onChange={(e) => setNewStReason(e.target.value)}
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-ces-green focus:outline-none"
                />
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowQuickNewStudentModal(false)}
                  className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-bold text-slate-600 hover:bg-slate-50"
                >
                  Cancelar
                </button>
                <button
                  type="submit"
                  disabled={savingQuickStudent}
                  className="rounded-xl bg-ces-green px-4 py-2 text-xs font-bold text-white hover:bg-ces-greenDark disabled:opacity-50"
                >
                  {savingQuickStudent
                    ? 'Salvando...'
                    : 'Cadastrar e Registrar Entrada'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}

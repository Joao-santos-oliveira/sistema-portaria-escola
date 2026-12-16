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
} from 'lucide-react';
import {
  apiRequest,
  formatDateOnlyBR,
  formatDateTimeBR,
  formatTimeBR,
} from '../lib/api';
import { DashboardSummary, Student } from '../types';
import { EventBadge } from '../components/EventBadge';

export function DashboardPage() {
  const [data, setData] = useState<DashboardSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [syncingDeviceId, setSyncingDeviceId] = useState<number | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [presentSearch, setPresentSearch] = useState('');

  // Registro manual rápido (caso o aluno esqueça o cartão em casa)
  const [showManualModal, setShowManualModal] = useState(false);
  const [allStudents, setAllStudents] = useState<Student[]>([]);
  const [manualStudentId, setManualStudentId] = useState<string>('');
  const [manualDirection, setManualDirection] = useState<string>('');
  const [manualReason, setManualReason] = useState('Esqueceu o cartão RFID');
  const [savingManual, setSavingManual] = useState(false);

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

  const openManualEntry = async () => {
    setShowManualModal(true);
    if (allStudents.length === 0) {
      const list = await apiRequest<Student[]>('/api/v1/students?is_active=true');
      setAllStudents(list);
      if (list.length > 0) setManualStudentId(String(list[0].id));
    }
  };

  const submitManualEntry = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!manualStudentId) return;
    setSavingManual(true);
    try {
      await apiRequest('/api/v1/events/manual', {
        method: 'POST',
        body: JSON.stringify({
          student_id: Number(manualStudentId),
          forced_direction: manualDirection || null,
          reason: manualReason,
        }),
      });
      setShowManualModal(false);
      setFeedback('Passagem manual registrada com sucesso.');
      await loadDashboard();
    } catch (err) {
      setFeedback(
        err instanceof Error ? err.message : 'Falha no lançamento manual.'
      );
    } finally {
      setSavingManual(false);
    }
  };

  const filteredPresent = (data?.present_students || []).filter(
    (st) =>
      st.full_name.toLowerCase().includes(presentSearch.toLowerCase()) ||
      st.grade_class.toLowerCase().includes(presentSearch.toLowerCase()) ||
      st.enrollment_code.toLowerCase().includes(presentSearch.toLowerCase())
  );

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <div className="inline-flex items-center gap-2 text-xs font-bold text-ces-green bg-ces-greenLight px-3 py-1 rounded-full">
            <span className="h-2 w-2 rounded-full bg-ces-green animate-ping" />
            Monitoramento em Tempo Real (atualiza a cada 5s)
          </div>
          <h2 className="mt-2 text-2xl font-extrabold text-slate-900">
            Dashboard da Portaria —{' '}
            {data ? formatDateOnlyBR(data.school_date) : 'Carregando...'}
          </h2>
          <p className="text-sm text-slate-500">
            Inferência automática de Entrada/Saída sem botão físico e recuperação cronológica offline.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <button
            onClick={openManualEntry}
            className="inline-flex items-center gap-2 rounded-xl border border-ces-green/30 bg-white px-3.5 py-2.5 text-xs font-bold text-ces-greenDark hover:bg-ces-greenLight transition-colors shadow-sm"
          >
            <UserPlus className="h-4 w-4 text-ces-green" />
            Passagem Manual (Sem Cartão)
          </button>
          <button
            onClick={loadDashboard}
            className="inline-flex items-center gap-2 rounded-xl bg-ces-green px-4 py-2.5 text-xs font-bold text-white hover:bg-ces-greenDark transition-colors shadow-sm shadow-ces-green/20"
          >
            <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
            Atualizar Agora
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

      {/* KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <div className="bg-white rounded-2xl border border-slate-200/80 p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold uppercase tracking-wider text-slate-500">
              Presentes na Escola
            </span>
            <div className="h-9 w-9 rounded-xl bg-ces-greenLight text-ces-green flex items-center justify-center">
              <Users className="h-5 w-5" />
            </div>
          </div>
          <p className="mt-3 text-3xl font-extrabold text-slate-900">
            {data?.currently_inside_count ?? 0}
          </p>
          <p className="mt-1 text-xs text-slate-500">
            de {data?.total_active_students ?? 0} alunos ativos ({data?.unique_students_attended_today ?? 0}{' '}
            compareceram hoje)
          </p>
        </div>

        <div className="bg-white rounded-2xl border border-slate-200/80 p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold uppercase tracking-wider text-slate-500">
              Entradas Hoje
            </span>
            <div className="h-9 w-9 rounded-xl bg-emerald-50 text-emerald-600 flex items-center justify-center">
              <ArrowDownLeft className="h-5 w-5" />
            </div>
          </div>
          <p className="mt-3 text-3xl font-extrabold text-emerald-700">
            {data?.entries_today ?? 0}
          </p>
          <p className="mt-1 text-xs text-slate-500">
            {data?.offline_synced_today ?? 0} sincronizadas de buffer offline
          </p>
        </div>

        <div className="bg-white rounded-2xl border border-slate-200/80 p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold uppercase tracking-wider text-slate-500">
              Saídas Hoje
            </span>
            <div className="h-9 w-9 rounded-xl bg-sky-50 text-sky-600 flex items-center justify-center">
              <ArrowUpRight className="h-5 w-5" />
            </div>
          </div>
          <p className="mt-3 text-3xl font-extrabold text-sky-700">
            {data?.exits_today ?? 0}
          </p>
          <p className="mt-1 text-xs text-slate-500">
            {data?.duplicates_today ?? 0} repetições/ruídos filtrados (debounce)
          </p>
        </div>

        {/* Status do Leitor & Sincronização Manual */}
        <div className="bg-white rounded-2xl border border-slate-200/80 p-5 shadow-sm flex flex-col justify-between">
          {data?.devices && data.devices.length > 0 ? (
            <>
              <div>
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold uppercase tracking-wider text-slate-500">
                    Leitor Principal
                  </span>
                  {data.devices[0].is_online ? (
                    <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2.5 py-0.5 text-[11px] font-bold text-emerald-700">
                      <Wifi className="h-3 w-3" /> Ativo
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2.5 py-0.5 text-[11px] font-bold text-slate-600">
                      <WifiOff className="h-3 w-3" /> Aguardando Leitura
                    </span>
                  )}
                </div>
                <p className="mt-2 text-sm font-extrabold text-slate-900 truncate">
                  {data.devices[0].name}
                </p>
                <p className="text-[11px] text-slate-500 mt-0.5">
                  Último sinal: {formatDateTimeBR(data.devices[0].last_seen_at)}
                </p>
              </div>
              <button
                onClick={() => handleSyncDevice(data.devices[0].id)}
                disabled={syncingDeviceId === data.devices[0].id}
                className="mt-3 w-full inline-flex items-center justify-center gap-1.5 rounded-xl bg-slate-900 px-3 py-2 text-xs font-bold text-white hover:bg-slate-800 disabled:opacity-50 transition-colors"
              >
                <RefreshCw
                  className={`h-3.5 w-3.5 ${
                    syncingDeviceId === data.devices[0].id ? 'animate-spin' : ''
                  }`}
                />
                <span>
                  {syncingDeviceId === data.devices[0].id
                    ? 'Sincronizando...'
                    : 'Sincronizar Leitor'}
                </span>
              </button>
            </>
          ) : (
            <p className="text-xs text-slate-500">Nenhum leitor provisionado.</p>
          )}
        </div>
      </div>

      {/* Duas Colunas Principais: Alunos Presentes Agora & Leituras Recentes */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Quem está dentro da escola no momento */}
        <section className="lg:col-span-5 bg-white rounded-2xl border border-slate-200/80 shadow-sm flex flex-col">
          <div className="p-5 border-b border-slate-100">
            <div className="flex items-center justify-between">
              <div>
                <h3 className="text-base font-extrabold text-slate-900">
                  Dentro da Escola Agora
                </h3>
                <p className="text-xs text-slate-500">
                  Alunos com entrada registrada e ainda sem saída hoje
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

          <div className="divide-y divide-slate-100 max-h-[480px] overflow-y-auto">
            {filteredPresent.length === 0 ? (
              <div className="p-8 text-center">
                <p className="text-sm font-semibold text-slate-500">
                  Nenhum aluno presente no momento.
                </p>
                <p className="text-xs text-slate-400 mt-1">
                  Passe um cartão RFID ou execute o simulador CLI para testar em tempo real.
                </p>
              </div>
            ) : (
              filteredPresent.map((item) => (
                <div
                  key={item.student_id}
                  className="px-5 py-3.5 flex items-center justify-between gap-3 hover:bg-slate-50/70"
                >
                  <div className="min-w-0">
                    <p className="text-sm font-bold text-slate-900 truncate">
                      {item.full_name}
                    </p>
                    <p className="text-xs text-slate-500">
                      <span className="font-semibold text-ces-greenDark">
                        {item.grade_class}
                      </span>{' '}
                      • Matrícula {item.enrollment_code}
                    </p>
                  </div>
                  <div className="text-right shrink-0">
                    <span className="inline-flex items-center gap-1 text-xs font-bold text-emerald-700 bg-emerald-50 px-2.5 py-0.5 rounded-full">
                      <Clock className="h-3 w-3" />
                      {formatTimeBR(item.entered_at).slice(0, 5)}
                    </span>
                    <p className="text-[11px] text-slate-400 mt-0.5">
                      há {item.dwell_minutes} min
                    </p>
                  </div>
                </div>
              ))
            )}
          </div>
        </section>

        {/* Feed em Tempo Real das Leituras do Dia */}
        <section className="lg:col-span-7 bg-white rounded-2xl border border-slate-200/80 shadow-sm flex flex-col">
          <div className="p-5 border-b border-slate-100 flex items-center justify-between">
            <div>
              <h3 className="text-base font-extrabold text-slate-900">
                Últimas Leituras na Portaria
              </h3>
              <p className="text-xs text-slate-500">
                Histórico instantâneo de cartões EM4100 processados hoje
              </p>
            </div>
            <Link
              to="/relatorios"
              className="text-xs font-bold text-ces-green hover:underline"
            >
              Ver relatório completo →
            </Link>
          </div>

          <div className="overflow-x-auto max-h-[480px] overflow-y-auto">
            <table className="w-full text-left border-collapse">
              <thead className="bg-slate-50 sticky top-0 text-[11px] font-bold uppercase tracking-wider text-slate-500 border-b border-slate-100">
                <tr>
                  <th className="py-3 px-4">Horário</th>
                  <th className="py-3 px-4">Movimentação</th>
                  <th className="py-3 px-4">Aluno / Turma</th>
                  <th className="py-3 px-4">Cartão UID</th>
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
                    <tr key={ev.id} className="hover:bg-slate-50/70">
                      <td className="py-3 px-4 whitespace-nowrap">
                        <span className="font-mono text-xs font-bold text-slate-800">
                          {formatTimeBR(ev.occurred_at)}
                        </span>
                        <div className="flex flex-wrap gap-1 mt-0.5">
                          {ev.is_offline_sync && (
                            <span className="inline-block rounded bg-amber-100 text-amber-800 px-1.5 py-0.2 text-[10px] font-bold">
                              Sync Offline
                            </span>
                          )}
                          {ev.recalculated && (
                            <span
                              title="Reclassificado automaticamente após chegada de evento retroativo"
                              className="inline-flex items-center gap-0.5 rounded bg-purple-100 text-purple-800 px-1.5 py-0.2 text-[10px] font-bold"
                            >
                              <Sparkles className="h-2.5 w-2.5" />
                              Recalculado
                            </span>
                          )}
                        </div>
                      </td>
                      <td className="py-3 px-4 whitespace-nowrap">
                        <EventBadge type={ev.event_type} />
                      </td>
                      <td className="py-3 px-4">
                        {ev.student_name ? (
                          <div>
                            <p className="font-bold text-slate-900 text-xs sm:text-sm">
                              {ev.student_name}
                            </p>
                            <p className="text-xs text-slate-500">
                              {ev.grade_class} • {ev.enrollment_code}
                            </p>
                          </div>
                        ) : (
                          <span className="text-xs font-semibold text-amber-700">
                            Cartão sem aluno vinculado
                          </span>
                        )}
                      </td>
                      <td className="py-3 px-4 whitespace-nowrap font-mono text-xs text-slate-600">
                        {ev.card_uid}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>
      </div>

      {/* Modal de Passagem Manual */}
      {showManualModal && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-md w-full p-6 shadow-xl border border-slate-100">
            <h3 className="text-lg font-extrabold text-slate-900">
              Registrar Passagem Manual
            </h3>
            <p className="text-xs text-slate-500 mt-1">
              Útil quando o aluno esqueceu o cartão RFID em casa. O registro fica auditado.
            </p>

            <form onSubmit={submitManualEntry} className="mt-4 space-y-4">
              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">
                  Aluno
                </label>
                <select
                  value={manualStudentId}
                  onChange={(e) => setManualStudentId(e.target.value)}
                  className="w-full rounded-xl border border-slate-200 px-3 py-2.5 text-sm focus:border-ces-green focus:outline-none"
                  required
                >
                  {allStudents.map((st) => (
                    <option key={st.id} value={st.id}>
                      {st.full_name} ({st.grade_class} - {st.enrollment_code})
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">
                  Sentido da Movimentação
                </label>
                <select
                  value={manualDirection}
                  onChange={(e) => setManualDirection(e.target.value)}
                  className="w-full rounded-xl border border-slate-200 px-3 py-2.5 text-sm focus:border-ces-green focus:outline-none"
                >
                  <option value="">Automático (inferir pelo estado atual do dia)</option>
                  <option value="ENTRY">Forçar ENTRADA</option>
                  <option value="EXIT">Forçar SAÍDA</option>
                </select>
              </div>

              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">
                  Observação / Motivo
                </label>
                <input
                  type="text"
                  value={manualReason}
                  onChange={(e) => setManualReason(e.target.value)}
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-ces-green focus:outline-none"
                />
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowManualModal(false)}
                  className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-bold text-slate-600 hover:bg-slate-50"
                >
                  Cancelar
                </button>
                <button
                  type="submit"
                  disabled={savingManual}
                  className="rounded-xl bg-ces-green px-4 py-2 text-xs font-bold text-white hover:bg-ces-greenDark disabled:opacity-50"
                >
                  {savingManual ? 'Salvando...' : 'Confirmar Registro'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}

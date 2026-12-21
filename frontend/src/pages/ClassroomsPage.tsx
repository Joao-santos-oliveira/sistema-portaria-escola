import React, { useCallback, useEffect, useState } from 'react';
import {
  Plus,
  RefreshCw,
  Trash2,
  X,
  Usb,
  AlertCircle,
  RotateCw,
} from 'lucide-react';
import {
  apiRequest,
  formatDateOnlyBR,
  formatDateTimeBR,
  formatTimeBR,
} from '../lib/api';
import { ALL_STANDARD_CLASSES, SCHOOL_STAGES } from '../lib/schoolClasses';
import {
  ClassroomSummary,
  GradeHorariaItem,
  PresencaAulaItem,
  PresencaAulaStatus,
  SalaItem,
  SigaSyncStatus,
  SyncSigaLogItem,
} from '../types';

type TabKey = 'chamada' | 'salas' | 'grades' | 'siga';

const WEEKDAYS = [
  { value: 0, label: 'Segunda-feira', short: 'Seg' },
  { value: 1, label: 'Terça-feira', short: 'Ter' },
  { value: 2, label: 'Quarta-feira', short: 'Qua' },
  { value: 3, label: 'Quinta-feira', short: 'Qui' },
  { value: 4, label: 'Sexta-feira', short: 'Sex' },
  { value: 5, label: 'Sábado', short: 'Sáb' },
  { value: 6, label: 'Domingo', short: 'Dom' },
];

const STATUS_BADGE: Record<
  PresencaAulaStatus,
  { label: string; cls: string }
> = {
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
    label: 'SIGA Dry-Run',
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

export function ClassroomsPage() {
  const [tab, setTab] = useState<TabKey>('chamada');
  const [summary, setSummary] = useState<ClassroomSummary | null>(null);
  const [salas, setSalas] = useState<SalaItem[]>([]);
  const [grades, setGrades] = useState<GradeHorariaItem[]>([]);
  const [presencas, setPresencas] = useState<PresencaAulaItem[]>([]);
  const [sigaLogs, setSigaLogs] = useState<SyncSigaLogItem[]>([]);
  const [toast, setToast] = useState<string | null>(null);

  // Filtros
  const [filterSalaId, setFilterSalaId] = useState<string>('');
  const [filterDia, setFilterDia] = useState<string>(
    String(Math.min(4, new Date().getDay() === 0 ? 0 : new Date().getDay() - 1))
  );
  const [retryingLogId, setRetryingLogId] = useState<number | null>(null);

  // Modal Nova Aula na Grade
  const [showGradeModal, setShowGradeModal] = useState(false);
  const [grSalaId, setGrSalaId] = useState<string>('');
  const [grTurma, setGrTurma] = useState<string>('6º Ano EF');
  const [grDisc, setGrDisc] = useState<string>('');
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

  const notify = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast((c) => (c === msg ? null : c)), 4500);
  };

  const loadAll = useCallback(async () => {
    try {
      const presParams = new URLSearchParams();
      if (filterSalaId) presParams.set('sala_id', filterSalaId);

      const gradeParams = new URLSearchParams();
      if (filterSalaId) gradeParams.set('sala_id', filterSalaId);
      if (filterDia !== '') gradeParams.set('dia_semana', filterDia);

      const [sumData, salasData, presData, gradesData, logsData] =
        await Promise.all([
          apiRequest<ClassroomSummary>('/api/v1/salas/resumo'),
          apiRequest<SalaItem[]>('/api/v1/salas'),
          apiRequest<PresencaAulaItem[]>(
            `/api/v1/salas/presencas?${presParams.toString()}`
          ),
          apiRequest<GradeHorariaItem[]>(
            `/api/v1/salas/grades?${gradeParams.toString()}`
          ),
          apiRequest<SyncSigaLogItem[]>('/api/v1/siga/logs?limit=60'),
        ]);

      setSummary(sumData);
      setSalas(salasData);
      setPresencas(presData);
      setGrades(gradesData);
      setSigaLogs(logsData);
      if (salasData.length > 0 && !grSalaId) {
        setGrSalaId(String(salasData[0].id));
      }
    } catch (err) {
      console.error(err);
    }
  }, [filterSalaId, filterDia, grSalaId]);

  useEffect(() => {
    loadAll();
    const t = setInterval(loadAll, 6000);
    return () => clearInterval(t);
  }, [loadAll]);

  const handleSeed14Salas = async () => {
    await apiRequest('/api/v1/salas/seed-14?include_sample_schedules=true', {
      method: 'POST',
    });
    notify('14 salas padrão e grade horária inicial criadas com sucesso.');
    await loadAll();
  };

  const handleCreateGrade = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await apiRequest('/api/v1/salas/grades', {
        method: 'POST',
        body: JSON.stringify({
          sala_id: Number(grSalaId),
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
      setGrDisc('');
      setGrSigaId('');
      notify('Aula adicionada à grade horária.');
      await loadAll();
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Erro ao criar horário.');
    }
  };

  const handleDeleteGrade = async (gradeId: number) => {
    await apiRequest(`/api/v1/salas/grades/${gradeId}`, { method: 'DELETE' });
    notify('Horário removido.');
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
      notify('Sala cadastrada.');
      await loadAll();
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Erro ao cadastrar sala.');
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

  return (
    <div className="space-y-8">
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

      {/* Cabeçalho Minimalista */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <p className="text-xs font-medium text-slate-500">
            {summary ? formatDateOnlyBR(summary.school_date) : 'Hoje'} • Coleta Passiva USB HID 125 kHz & Integração SIGA Activesoft
          </p>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900 mt-1">
            Chamada nas 14 Salas & Diário SIGA
          </h1>
        </div>

        <div className="flex items-center gap-2.5">
          {salas.length === 0 && (
            <button
              onClick={handleSeed14Salas}
              className="rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
            >
              Inicializar 14 Salas Padrão
            </button>
          )}
          <button
            onClick={() => setShowGradeModal(true)}
            disabled={salas.length === 0}
            className="inline-flex items-center gap-1.5 rounded-xl bg-ces-green px-4 py-2.5 text-xs font-semibold text-white hover:bg-ces-greenDark disabled:opacity-40 transition-colors"
          >
            <Plus className="h-4 w-4" />
            Nova Aula na Grade
          </button>
        </div>
      </div>

      {/* 4 KPIs Limpos */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-white rounded-2xl border border-slate-200/75 p-5">
          <p className="text-xs font-medium text-slate-500">Salas ativas (USB HID)</p>
          <p className="mt-2 text-3xl font-semibold tracking-tight text-slate-900">
            {summary?.total_salas_ativas ?? salas.length}
          </p>
          <p className="mt-1 text-xs text-slate-400">
            {summary?.total_grades_hoje ?? 0} aulas previstas hoje
          </p>
        </div>

        <div className="bg-white rounded-2xl border border-slate-200/75 p-5">
          <p className="text-xs font-medium text-slate-500">Presenças em aula hoje</p>
          <p className="mt-2 text-3xl font-semibold tracking-tight text-slate-900">
            {summary?.presencas_validas_hoje ?? 0}
          </p>
          <p className="mt-1 text-xs text-slate-400">
            {summary?.atrasos_hoje ?? 0} com atraso tolerado
          </p>
        </div>

        <div className="bg-white rounded-2xl border border-slate-200/75 p-5">
          <p className="text-xs font-medium text-slate-500">Sincronizados SIGA</p>
          <p className="mt-2 text-3xl font-semibold tracking-tight text-slate-900">
            {summary?.siga_sincronizados ?? 0}
          </p>
          <p className="mt-1 text-xs text-slate-400">
            {summary?.siga_pendentes ?? 0} na fila • {summary?.siga_falhas ?? 0} falhas
          </p>
        </div>

        <div className="bg-white rounded-2xl border border-slate-200/75 p-5">
          <p className="text-xs font-medium text-slate-500">Na escola × sem sala</p>
          <p className="mt-2 text-3xl font-semibold tracking-tight text-slate-900">
            {summary?.missing_in_classroom_alerts.length ?? 0}
          </p>
          <p className="mt-1 text-xs text-slate-400">
            entraram na portaria, sem leitura em sala
          </p>
        </div>
      </div>

      {/* Alerta inteligente: Alunos dentro da escola (Portaria) que não registraram cartão em nenhuma sala */}
      {summary && summary.missing_in_classroom_alerts.length > 0 && (
        <div className="rounded-2xl bg-amber-50/75 border border-amber-200/80 p-4 text-xs">
          <div className="flex items-center gap-2 font-semibold text-amber-900 mb-2">
            <AlertCircle className="h-4 w-4 text-amber-600" />
            <span>
              Atenção Coordenação: {summary.missing_in_classroom_alerts.length}{' '}
              aluno(s) entraram pela portaria hoje, mas ainda não passaram o cartão no leitor da sala:
            </span>
          </div>
          <div className="flex flex-wrap gap-2">
            {summary.missing_in_classroom_alerts.map((al) => (
              <span
                key={al.student_id}
                className="inline-flex items-center gap-1.5 rounded-lg bg-white border border-amber-200 px-2.5 py-1 text-slate-800"
              >
                <strong className="font-semibold">{al.full_name}</strong>
                <span className="text-slate-500">({al.grade_class})</span>
                <span className="text-slate-400 font-mono">
                  portaria {formatTimeBR(al.gate_entered_at).slice(0, 5)}
                </span>
              </span>
            ))}
          </div>
        </div>
      )}

      {/* Área Principal com Segmented Control */}
      <section className="bg-white rounded-2xl border border-slate-200/75 overflow-hidden">
        <div className="px-5 py-4 border-b border-slate-100 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="inline-flex flex-wrap rounded-xl bg-slate-100/90 p-1 gap-0.5 self-start">
            {(
              [
                { id: 'chamada', label: `Chamada por Aula (${presencas.length})` },
                { id: 'salas', label: `14 Salas USB (${salas.length})` },
                { id: 'grades', label: `Grade Horária (${grades.length})` },
                { id: 'siga', label: `Fila SIGA (${sigaLogs.length})` },
              ] as { id: TabKey; label: string }[]
            ).map((t) => (
              <button
                key={t.id}
                onClick={() => setTab(t.id)}
                className={`rounded-lg px-3.5 py-1.5 text-xs font-semibold transition-all ${
                  tab === t.id
                    ? 'bg-white text-slate-900 shadow-2xs'
                    : 'text-slate-500 hover:text-slate-900'
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>

          <div className="flex items-center gap-2">
            {(tab === 'chamada' || tab === 'grades') && (
              <select
                value={filterSalaId}
                onChange={(e) => setFilterSalaId(e.target.value)}
                className="rounded-xl border border-slate-200 px-3 py-1.5 text-xs text-slate-700 bg-white focus:outline-none"
              >
                <option value="">Todas as 14 Salas</option>
                {salas.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.nome}
                  </option>
                ))}
              </select>
            )}

            {tab === 'grades' && (
              <select
                value={filterDia}
                onChange={(e) => setFilterDia(e.target.value)}
                className="rounded-xl border border-slate-200 px-3 py-1.5 text-xs text-slate-700 bg-white focus:outline-none"
              >
                <option value="">Semana inteira</option>
                {WEEKDAYS.map((w) => (
                  <option key={w.value} value={w.value}>
                    {w.label}
                  </option>
                ))}
              </select>
            )}

            {tab === 'salas' && (
              <button
                onClick={() => setShowSalaModal(true)}
                className="inline-flex items-center gap-1 rounded-xl border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                <Plus className="h-3.5 w-3.5" />
                Adicionar Sala
              </button>
            )}

            <button
              onClick={loadAll}
              title="Atualizar"
              className="p-1.5 rounded-lg text-slate-400 hover:text-slate-800 hover:bg-slate-100"
            >
              <RefreshCw className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>

        {/* SUB-ABA 1: CHAMADA POR AULA */}
        {tab === 'chamada' && (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-slate-100 text-[11px] font-medium text-slate-400">
                  <th className="py-3 px-5">Horário</th>
                  <th className="py-3 px-5">Aluno</th>
                  <th className="py-3 px-5">Sala</th>
                  <th className="py-3 px-5">Aula / Disciplina Resolvida</th>
                  <th className="py-3 px-5">Situação</th>
                  <th className="py-3 px-5 text-right">SIGA Activesoft</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-sm">
                {presencas.length === 0 ? (
                  <tr>
                    <td
                      colSpan={6}
                      className="py-14 text-center text-sm text-slate-400"
                    >
                      Nenhuma leitura registrada nos leitores USB das salas na data de hoje.
                    </td>
                  </tr>
                ) : (
                  presencas.map((p) => {
                    const stCfg = STATUS_BADGE[p.status] || STATUS_BADGE.PRESENT;
                    const sgCfg =
                      SIGA_BADGE[p.siga_sync_status] || SIGA_BADGE.SKIPPED;
                    return (
                      <tr key={p.id} className="hover:bg-slate-50/60">
                        <td className="py-3.5 px-5 font-mono text-xs text-slate-500 whitespace-nowrap">
                          {formatTimeBR(p.occurred_at)}
                        </td>
                        <td className="py-3.5 px-5">
                          <p className="font-medium text-slate-900">
                            {p.student_name || 'Cartão não vinculado'}
                          </p>
                          <p className="text-xs text-slate-400">
                            {p.student_grade_class || p.card_uid}
                          </p>
                        </td>
                        <td className="py-3.5 px-5 text-xs text-slate-600">
                          {p.sala_nome}
                        </td>
                        <td className="py-3.5 px-5 text-xs text-slate-700">
                          {p.disciplina ? (
                            <>
                              <span className="font-medium text-slate-900">
                                {p.disciplina}
                              </span>
                              <span className="block text-slate-400">
                                {p.horario_aula} • {p.turma_aula}
                              </span>
                            </>
                          ) : (
                            <span className="text-slate-400">
                              Sem horário ativo na sala
                            </span>
                          )}
                        </td>
                        <td className="py-3.5 px-5 whitespace-nowrap">
                          <span
                            className={`inline-flex rounded-full border px-2.5 py-0.5 text-xs font-medium ${stCfg.cls}`}
                          >
                            {stCfg.label}
                          </span>
                        </td>
                        <td className="py-3.5 px-5 whitespace-nowrap text-right">
                          <span
                            className={`inline-flex rounded-full border px-2.5 py-0.5 text-xs font-medium ${sgCfg.cls}`}
                          >
                            {sgCfg.label}
                          </span>
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        )}

        {/* SUB-ABA 2: 14 SALAS (LEITORES USB HID) */}
        {tab === 'salas' && (
          <div className="p-5 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {salas.map((s) => (
              <div
                key={s.id}
                className="rounded-2xl border border-slate-200/80 p-4 flex flex-col justify-between hover:border-slate-300 transition-colors"
              >
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-xs font-semibold text-ces-green bg-ces-greenLight px-2.5 py-0.5 rounded-md">
                      {s.codigo}
                    </span>
                    <span className="inline-flex items-center gap-1 text-[11px] text-slate-400">
                      <Usb className="h-3.5 w-3.5" />
                      USB HID 125 kHz
                    </span>
                  </div>
                  <h3 className="mt-3 text-sm font-semibold text-slate-900">
                    {s.nome}
                  </h3>
                  <p className="text-xs text-slate-500 mt-0.5">
                    Turma padrão: {s.turma_padrao || 'Multiturma'}
                  </p>
                </div>

                <div className="mt-4 pt-3 border-t border-slate-100 flex items-center justify-between text-xs text-slate-500">
                  <span>{s.grades_count} aulas/semana</span>
                  <span className="font-medium text-slate-700">
                    {s.presencas_hoje} presenças hoje
                  </span>
                </div>
              </div>
            ))}
          </div>
        )}

        {/* SUB-ABA 3: GRADE HORÁRIA */}
        {tab === 'grades' && (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-slate-100 text-[11px] font-medium text-slate-400">
                  <th className="py-3 px-5">Dia</th>
                  <th className="py-3 px-5">Horário</th>
                  <th className="py-3 px-5">Sala</th>
                  <th className="py-3 px-5">Turma</th>
                  <th className="py-3 px-5">Disciplina / Professor</th>
                  <th className="py-3 px-5">Código Diário SIGA</th>
                  <th className="py-3 px-5 text-right">Ação</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-sm">
                {grades.length === 0 ? (
                  <tr>
                    <td
                      colSpan={7}
                      className="py-14 text-center text-sm text-slate-400"
                    >
                      Nenhuma aula cadastrada para os filtros selecionados.
                    </td>
                  </tr>
                ) : (
                  grades.map((g) => (
                    <tr key={g.id} className="hover:bg-slate-50/60">
                      <td className="py-3 px-5 text-xs font-medium text-slate-700">
                        {WEEKDAYS.find((w) => w.value === g.dia_semana)?.short}
                      </td>
                      <td className="py-3 px-5 font-mono text-xs text-slate-700 whitespace-nowrap">
                        {g.hora_inicio.slice(0, 5)} – {g.hora_fim.slice(0, 5)}
                      </td>
                      <td className="py-3 px-5 text-xs text-slate-600">
                        {g.sala_nome || `Sala #${g.sala_id}`}
                      </td>
                      <td className="py-3 px-5 text-xs font-medium text-slate-800">
                        {g.turma}
                      </td>
                      <td className="py-3 px-5 text-xs">
                        <span className="font-medium text-slate-900">
                          {g.disciplina}
                        </span>
                        {g.professor_nome && (
                          <span className="text-slate-400">
                            {' '}
                            • {g.professor_nome}
                          </span>
                        )}
                      </td>
                      <td className="py-3 px-5 font-mono text-xs text-slate-500">
                        {g.siga_diario_id || '—'}
                      </td>
                      <td className="py-3 px-5 text-right">
                        <button
                          onClick={() => handleDeleteGrade(g.id)}
                          className="p-1 text-slate-400 hover:text-rose-600"
                          title="Remover horário"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        )}

        {/* SUB-ABA 4: AUDITORIA FILA SIGA ACTIVESOFT */}
        {tab === 'siga' && (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-slate-100 text-[11px] font-medium text-slate-400">
                  <th className="py-3 px-5">Data/Hora</th>
                  <th className="py-3 px-5">Aluno</th>
                  <th className="py-3 px-5">Turma / Disciplina</th>
                  <th className="py-3 px-5">Status SIGA</th>
                  <th className="py-3 px-5">HTTP / Retorno</th>
                  <th className="py-3 px-5 text-right">Reprocessar</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-sm">
                {sigaLogs.length === 0 ? (
                  <tr>
                    <td
                      colSpan={6}
                      className="py-14 text-center text-sm text-slate-400"
                    >
                      Nenhum registro na fila de sincronização com o SIGA Activesoft ainda.
                    </td>
                  </tr>
                ) : (
                  sigaLogs.map((log) => {
                    const cfg = SIGA_BADGE[log.status] || SIGA_BADGE.PENDING;
                    return (
                      <tr key={log.id} className="hover:bg-slate-50/60">
                        <td className="py-3 px-5 text-xs text-slate-500 whitespace-nowrap">
                          {formatDateTimeBR(log.created_at)}
                        </td>
                        <td className="py-3 px-5">
                          <p className="text-xs font-semibold text-slate-900">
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
                            className={`inline-flex rounded-full border px-2.5 py-0.5 text-xs font-medium ${cfg.cls}`}
                          >
                            {cfg.label} ({log.attempts}x)
                          </span>
                        </td>
                        <td className="py-3 px-5 text-xs text-slate-500 max-w-xs truncate">
                          {log.http_status ? `HTTP ${log.http_status} — ` : ''}
                          {log.error_message || log.response_summary || 'Aguardando worker'}
                        </td>
                        <td className="py-3 px-5 text-right whitespace-nowrap">
                          {log.status !== 'SUCCESS' && (
                            <button
                              disabled={retryingLogId === log.id}
                              onClick={() => handleRetrySiga(log.id)}
                              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-40"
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
                  })
                )}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Modal: Nova Aula na Grade Horária */}
      {showGradeModal && (
        <div className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-lg w-full p-6 shadow-xl border border-slate-100">
            <div className="flex items-center justify-between">
              <h3 className="text-base font-semibold text-slate-900">
                Nova aula na Grade Horária
              </h3>
              <button
                onClick={() => setShowGradeModal(false)}
                className="text-slate-400 hover:text-slate-700"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <form onSubmit={handleCreateGrade} className="mt-4 space-y-3.5">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">
                    Sala de Aula
                  </label>
                  <select
                    value={grSalaId}
                    onChange={(e) => {
                      setGrSalaId(e.target.value);
                      const found = salas.find(
                        (s) => String(s.id) === e.target.value
                      );
                      if (found?.turma_padrao) setGrTurma(found.turma_padrao);
                    }}
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm bg-white"
                    required
                  >
                    {salas.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.nome}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">
                    Turma
                  </label>
                  <select
                    value={grTurma}
                    onChange={(e) => setGrTurma(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm bg-white"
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

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">
                    Disciplina *
                  </label>
                  <input
                    type="text"
                    required
                    value={grDisc}
                    onChange={(e) => setGrDisc(e.target.value)}
                    placeholder="Ex.: Matemática"
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
                  />
                </div>

                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">
                    Professor (opcional)
                  </label>
                  <input
                    type="text"
                    value={grProf}
                    onChange={(e) => setGrProf(e.target.value)}
                    placeholder="Ex.: Prof. Marcos"
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
                  />
                </div>
              </div>

              <div className="grid grid-cols-3 gap-3">
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">
                    Dia da semana
                  </label>
                  <select
                    value={grDia}
                    onChange={(e) => setGrDia(Number(e.target.value))}
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm bg-white"
                  >
                    {WEEKDAYS.map((w) => (
                      <option key={w.value} value={w.value}>
                        {w.label}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">
                    Início
                  </label>
                  <input
                    type="time"
                    required
                    value={grInicio}
                    onChange={(e) => setGrInicio(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
                  />
                </div>

                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">
                    Término
                  </label>
                  <input
                    type="time"
                    required
                    value={grFim}
                    onChange={(e) => setGrFim(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">
                  Código do Diário no SIGA Activesoft (opcional)
                </label>
                <input
                  type="text"
                  value={grSigaId}
                  onChange={(e) => setGrSigaId(e.target.value)}
                  placeholder="Ex.: DIARIO-1435-MAT-6EF"
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm font-mono"
                />
              </div>

              <div className="flex justify-end gap-2 pt-3">
                <button
                  type="button"
                  onClick={() => setShowGradeModal(false)}
                  className="rounded-xl px-4 py-2 text-xs font-medium text-slate-600 hover:bg-slate-100"
                >
                  Cancelar
                </button>
                <button
                  type="submit"
                  className="rounded-xl bg-ces-green px-4 py-2 text-xs font-semibold text-white hover:bg-ces-greenDark"
                >
                  Salvar Horário
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Modal: Nova Sala */}
      {showSalaModal && (
        <div className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-md w-full p-6 shadow-xl border border-slate-100">
            <div className="flex items-center justify-between">
              <h3 className="text-base font-semibold text-slate-900">
                Cadastrar Sala de Aula
              </h3>
              <button
                onClick={() => setShowSalaModal(false)}
                className="text-slate-400 hover:text-slate-700"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <form onSubmit={handleCreateSala} className="mt-4 space-y-3.5">
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">
                  Código Identificador (`SALA_ID` no PC da sala)
                </label>
                <input
                  type="text"
                  required
                  value={sCodigo}
                  onChange={(e) => setSCodigo(e.target.value)}
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm font-mono"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">
                  Nome da Sala
                </label>
                <input
                  type="text"
                  required
                  value={sNome}
                  onChange={(e) => setSNome(e.target.value)}
                  placeholder="Ex.: Sala 15 — Laboratório"
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">
                  Turma Padrão
                </label>
                <select
                  value={sTurma}
                  onChange={(e) => setSTurma(e.target.value)}
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm bg-white"
                >
                  <option value="">Sem turma fixa (Multiturma)</option>
                  {ALL_STANDARD_CLASSES.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </select>
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowSalaModal(false)}
                  className="rounded-xl px-4 py-2 text-xs font-medium text-slate-600 hover:bg-slate-100"
                >
                  Cancelar
                </button>
                <button
                  type="submit"
                  className="rounded-xl bg-ces-green px-4 py-2 text-xs font-semibold text-white hover:bg-ces-greenDark"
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

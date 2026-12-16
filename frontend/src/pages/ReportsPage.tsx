import React, { useCallback, useEffect, useState } from 'react';
import {
  Download,
  FileSpreadsheet,
  Filter,
  Sparkles,
  ChevronLeft,
  ChevronRight,
  MessageSquare,
} from 'lucide-react';
import {
  apiRequest,
  downloadAuthenticatedFile,
  formatDateOnlyBR,
  formatTimeBR,
} from '../lib/api';
import {
  AccessEventItem,
  AccessEventType,
  PaginatedEventsResponse,
  Student,
} from '../types';
import { EventBadge } from '../components/EventBadge';
import { ObservationModal } from '../components/ObservationModal';

function getTodayISO(): string {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, '0');
  const d = String(now.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

export function ReportsPage() {
  const today = getTodayISO();
  const [startDate, setStartDate] = useState(today);
  const [endDate, setEndDate] = useState(today);
  const [gradeClass, setGradeClass] = useState('');
  const [studentId, setStudentId] = useState('');
  const [eventType, setEventType] = useState<string>('');
  const [page, setPage] = useState(1);

  const [classes, setClasses] = useState<string[]>([]);
  const [students, setStudents] = useState<Student[]>([]);
  const [report, setReport] = useState<PaginatedEventsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [exporting, setExporting] = useState<'csv' | 'xlsx' | null>(null);
  const [obsTarget, setObsTarget] = useState<AccessEventItem | null>(null);
  const [savingObs, setSavingObs] = useState(false);

  useEffect(() => {
    Promise.all([
      apiRequest<string[]>('/api/v1/students/classes'),
      apiRequest<Student[]>('/api/v1/students'),
    ]).then(([cls, sts]) => {
      setClasses(cls);
      setStudents(sts);
    });
  }, []);

  const buildQueryParams = useCallback(
    (includePagination = true) => {
      const params = new URLSearchParams();
      if (startDate) params.set('start_date', startDate);
      if (endDate) params.set('end_date', endDate);
      if (gradeClass) params.set('grade_class', gradeClass);
      if (studentId) params.set('student_id', studentId);
      if (eventType) params.set('event_type', eventType);
      if (includePagination) {
        params.set('page', String(page));
        params.set('page_size', '40');
      }
      return params;
    },
    [startDate, endDate, gradeClass, studentId, eventType, page]
  );

  const loadReport = useCallback(async () => {
    setLoading(true);
    try {
      const params = buildQueryParams(true);
      const data = await apiRequest<PaginatedEventsResponse>(
        `/api/v1/reports/events?${params.toString()}`
      );
      setReport(data);
    } finally {
      setLoading(false);
    }
  }, [buildQueryParams]);

  useEffect(() => {
    loadReport();
  }, [loadReport]);

  const handleExport = async (format: 'csv' | 'xlsx') => {
    setExporting(format);
    try {
      const params = buildQueryParams(false);
      params.set('format', format);
      await downloadAuthenticatedFile(
        `/api/v1/reports/export?${params.toString()}`,
        `portaria_sarom_${startDate}_${endDate}.${format}`
      );
    } catch (err) {
      alert(err instanceof Error ? err.message : 'Erro ao exportar planilha.');
    } finally {
      setExporting(null);
    }
  };

  const handleSaveObservation = async (note: string) => {
    if (!obsTarget) return;
    setSavingObs(true);
    try {
      await apiRequest(`/api/v1/events/${obsTarget.id}/operator-action`, {
        method: 'PATCH',
        body: JSON.stringify({ observation: note }),
      });
      setObsTarget(null);
      await loadReport();
    } finally {
      setSavingObs(false);
    }
  };

  const totalPages = report
    ? Math.max(1, Math.ceil(report.total / report.page_size))
    : 1;

  return (
    <div className="space-y-6">
      {/* Header + Export Actions */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <p className="text-xs font-medium text-slate-500">
            Histórico Completo & Planilhas Tabulares
          </p>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900 mt-1">
            Auditoria de Movimentações
          </h1>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <button
            onClick={() => handleExport('csv')}
            disabled={exporting !== null}
            className="inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-xs font-bold text-slate-700 hover:bg-slate-50 shadow-sm disabled:opacity-50"
          >
            <Download className="h-4 w-4 text-ces-green" />
            {exporting === 'csv' ? 'Gerando CSV...' : 'Exportar CSV'}
          </button>
          <button
            onClick={() => handleExport('xlsx')}
            disabled={exporting !== null}
            className="inline-flex items-center gap-2 rounded-xl bg-ces-green px-4 py-2.5 text-xs font-bold text-white hover:bg-ces-greenDark shadow-sm shadow-ces-green/20 disabled:opacity-50"
          >
            <FileSpreadsheet className="h-4 w-4" />
            {exporting === 'xlsx'
              ? 'Gerando Excel...'
              : 'Baixar Planilha Excel (.xlsx)'}
          </button>
        </div>
      </div>

      {/* Painel de Filtros */}
      <div className="bg-white rounded-2xl border border-slate-200/80 p-4 shadow-sm">
        <div className="flex items-center gap-2 text-xs font-extrabold uppercase tracking-wider text-slate-500 mb-3">
          <Filter className="h-3.5 w-3.5 text-ces-green" />
          Filtros de Consulta e Exportação
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
          <div>
            <label className="block text-[11px] font-bold text-slate-600 mb-1">
              Data Inicial
            </label>
            <input
              type="date"
              value={startDate}
              onChange={(e) => {
                setStartDate(e.target.value);
                setPage(1);
              }}
              className="w-full rounded-xl border border-slate-200 bg-slate-50/70 px-3 py-2 text-xs font-semibold focus:bg-white focus:border-ces-green focus:outline-none"
            />
          </div>

          <div>
            <label className="block text-[11px] font-bold text-slate-600 mb-1">
              Data Final
            </label>
            <input
              type="date"
              value={endDate}
              onChange={(e) => {
                setEndDate(e.target.value);
                setPage(1);
              }}
              className="w-full rounded-xl border border-slate-200 bg-slate-50/70 px-3 py-2 text-xs font-semibold focus:bg-white focus:border-ces-green focus:outline-none"
            />
          </div>

          <div>
            <label className="block text-[11px] font-bold text-slate-600 mb-1">
              Turma
            </label>
            <select
              value={gradeClass}
              onChange={(e) => {
                setGradeClass(e.target.value);
                setPage(1);
              }}
              className="w-full rounded-xl border border-slate-200 bg-slate-50/70 px-3 py-2 text-xs font-semibold focus:bg-white focus:border-ces-green focus:outline-none"
            >
              <option value="">Todas as Turmas</option>
              {classes.map((cls) => (
                <option key={cls} value={cls}>
                  {cls}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-[11px] font-bold text-slate-600 mb-1">
              Aluno
            </label>
            <select
              value={studentId}
              onChange={(e) => {
                setStudentId(e.target.value);
                setPage(1);
              }}
              className="w-full rounded-xl border border-slate-200 bg-slate-50/70 px-3 py-2 text-xs font-semibold focus:bg-white focus:border-ces-green focus:outline-none"
            >
              <option value="">Todos os Alunos</option>
              {students.map((st) => (
                <option key={st.id} value={st.id}>
                  {st.full_name} ({st.grade_class})
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-[11px] font-bold text-slate-600 mb-1">
              Tipo de Movimentação
            </label>
            <select
              value={eventType}
              onChange={(e) => {
                setEventType(e.target.value as AccessEventType | '');
                setPage(1);
              }}
              className="w-full rounded-xl border border-slate-200 bg-slate-50/70 px-3 py-2 text-xs font-semibold focus:bg-white focus:border-ces-green focus:outline-none"
            >
              <option value="">Todos os Tipos</option>
              <option value="ENTRY">Somente Entradas</option>
              <option value="EXIT">Somente Saídas</option>
              <option value="BLOCKED_EARLY_EXIT">Saídas Precoces Bloqueadas</option>
              <option value="IGNORED_BY_OPERATOR">Ignorados pela Portaria</option>
              <option value="DUPLICATE">Repetições / Ruídos</option>
              <option value="UNKNOWN_CARD">Cartões Desconhecidos</option>
              <option value="IGNORED_INACTIVE">Alunos Inativos</option>
            </select>
          </div>
        </div>
      </div>

      {/* Tabela de Resultados */}
      <div className="bg-white rounded-2xl border border-slate-200/80 shadow-sm overflow-hidden">
        <div className="px-5 py-3.5 border-b border-slate-100 flex items-center justify-between">
          <span className="text-xs font-bold text-slate-600">
            Total encontrado: <strong className="text-slate-900">{report?.total ?? 0}</strong>{' '}
            registro(s)
          </span>
          <span className="text-[11px] text-slate-400">
            A planilha Excel (.xlsx) inclui 2 abas: Movimentações e Resumo de Frequência por Aluno
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead className="bg-slate-50 text-[11px] font-bold uppercase tracking-wider text-slate-500 border-b border-slate-100">
              <tr>
                <th className="py-3 px-4">Data / Hora Real</th>
                <th className="py-3 px-4">Estado</th>
                <th className="py-3 px-4">Aluno</th>
                <th className="py-3 px-4">Turma</th>
                <th className="py-3 px-4">Observação (Planilha)</th>
                <th className="py-3 px-4 text-right">Anotar</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-sm">
              {loading ? (
                <tr>
                  <td colSpan={6} className="py-10 text-center text-xs text-slate-400">
                    Consultando registros...
                  </td>
                </tr>
              ) : !report || report.items.length === 0 ? (
                <tr>
                  <td colSpan={6} className="py-10 text-center text-xs text-slate-400">
                    Nenhuma movimentação encontrada para o período e filtros informados.
                  </td>
                </tr>
              ) : (
                report.items.map((ev) => (
                  <tr key={ev.id} className="hover:bg-slate-50/70">
                    <td className="py-3 px-4 whitespace-nowrap">
                      <span className="text-xs font-bold text-slate-900">
                        {formatDateOnlyBR(ev.school_date)}
                      </span>{' '}
                      <span className="font-mono text-xs text-slate-600">
                        {formatTimeBR(ev.occurred_at)}
                      </span>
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
                          <p className="text-[11px] text-slate-500 font-mono">
                            {ev.enrollment_code}
                          </p>
                        </div>
                      ) : (
                        <span className="text-xs text-amber-700 font-semibold">
                          Não vinculado
                        </span>
                      )}
                    </td>
                    <td className="py-3 px-4 text-xs font-semibold text-slate-700">
                      {ev.grade_class || '—'}
                    </td>
                    <td className="py-3 px-4 text-xs text-slate-600">
                      {ev.observation ? (
                        <span className="text-slate-700 font-medium">
                          {ev.observation}
                        </span>
                      ) : (
                        <span className="text-slate-400">—</span>
                      )}
                      <div className="flex flex-wrap gap-1 mt-0.5">
                        {ev.is_manual_entry && (
                          <span className="rounded bg-ces-greenLight text-ces-greenDark px-1.5 text-[10px] font-semibold">
                            Sem Cartão
                          </span>
                        )}
                        {ev.is_offline_sync && (
                          <span className="rounded bg-amber-100 text-amber-800 px-1.5 text-[10px] font-semibold">
                            Offline Sync
                          </span>
                        )}
                        {ev.recalculated && (
                          <span className="inline-flex items-center gap-0.5 rounded bg-purple-100 text-purple-800 px-1.5 text-[10px] font-semibold">
                            <Sparkles className="h-2.5 w-2.5" />
                            Recalculado
                          </span>
                        )}
                      </div>
                    </td>
                    <td className="py-3 px-4 text-right whitespace-nowrap">
                      <button
                        onClick={() => setObsTarget(ev)}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-600 hover:border-slate-300 hover:text-slate-900 transition-colors"
                      >
                        <MessageSquare className="h-3.5 w-3.5" />
                        <span>{ev.observation ? 'Editar' : '+ Observação'}</span>
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        {/* Paginação */}
        {totalPages > 1 && (
          <div className="px-5 py-3 border-t border-slate-100 flex items-center justify-between text-xs">
            <span className="text-slate-500">
              Página {page} de {totalPages}
            </span>
            <div className="flex gap-2">
              <button
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 font-bold text-slate-700 disabled:opacity-40"
              >
                <ChevronLeft className="h-3.5 w-3.5" /> Anterior
              </button>
              <button
                disabled={page >= totalPages}
                onClick={() => setPage((p) => p + 1)}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 font-bold text-slate-700 disabled:opacity-40"
              >
                Próxima <ChevronRight className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        )}
      </div>

      <ObservationModal
        open={Boolean(obsTarget)}
        studentLabel={obsTarget?.student_name || obsTarget?.card_uid || ''}
        timeLabel={
          obsTarget
            ? `${formatDateOnlyBR(obsTarget.school_date)} ${formatTimeBR(
                obsTarget.occurred_at
              )}`
            : ''
        }
        initialValue={obsTarget?.observation || ''}
        saving={savingObs}
        onClose={() => setObsTarget(null)}
        onSave={handleSaveObservation}
      />
    </div>
  );
}

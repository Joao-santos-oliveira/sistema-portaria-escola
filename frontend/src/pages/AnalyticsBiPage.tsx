import { useCallback, useEffect, useState } from 'react';
import {
  FileText,
  FileSpreadsheet,
  Database,
  Copy,
  Check,
  Calendar,
  AlertTriangle,
  Phone,
} from 'lucide-react';
import {
  apiRequest,
  downloadAuthenticatedFile,
  formatDateOnlyBR,
} from '../lib/api';
import { SCHOOL_STAGES } from '../lib/schoolClasses';
import {
  FrequentForgotCardItem,
  PeriodAnalyticsResponse,
  PeriodGranularity,
} from '../types';

function getTodayISO(): string {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, '0');
  const d = String(now.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

const GRANULARITY_TABS: { id: PeriodGranularity; label: string }[] = [
  { id: 'daily', label: 'Diário' },
  { id: 'weekly', label: 'Semanal' },
  { id: 'monthly', label: 'Mensal' },
  { id: 'annual', label: 'Anual' },
];

export function AnalyticsBiPage() {
  const [granularity, setGranularity] = useState<PeriodGranularity>('weekly');
  const [referenceDate, setReferenceDate] = useState(getTodayISO());
  const [gradeClass, setGradeClass] = useState('');
  const [data, setData] = useState<PeriodAnalyticsResponse | null>(null);
  const [frequentForgot, setFrequentForgot] = useState<FrequentForgotCardItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [biUrl, setBiUrl] = useState('');
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState<'pdf' | 'closing' | 'xlsx' | 'pbids' | null>(null);

  const daysForBi =
    granularity === 'annual' ? 365 : granularity === 'monthly' ? 35 : 30;

  const loadPeriodAnalytics = useCallback(async () => {
    setLoading(true);
    try {
      const params = new URLSearchParams({
        granularity,
        reference_date: referenceDate,
      });
      if (gradeClass) params.set('grade_class', gradeClass);

      const forgotParams = new URLSearchParams({
        days: '30',
        min_occurrences: '3',
        reference_date: referenceDate,
      });
      if (gradeClass) forgotParams.set('grade_class', gradeClass);

      const [periodData, biInfo, forgotList] = await Promise.all([
        apiRequest<PeriodAnalyticsResponse>(
          `/api/v1/analytics/period?${params.toString()}`
        ),
        apiRequest<{ powerbi_web_xlsx_url: string }>(
          `/api/v1/bi/connection-info?days=${daysForBi}`
        ),
        apiRequest<FrequentForgotCardItem[]>(
          `/api/v1/analytics/frequent-forgot-cards?${forgotParams.toString()}`
        ).catch(() => [] as FrequentForgotCardItem[]),
      ]);
      setData(periodData);
      setFrequentForgot(forgotList);
      const urlObj = new URL(biInfo.powerbi_web_xlsx_url);
      setBiUrl(`${window.location.origin}${urlObj.pathname}${urlObj.search}`);
    } finally {
      setLoading(false);
    }
  }, [granularity, referenceDate, gradeClass, daysForBi]);

  useEffect(() => {
    loadPeriodAnalytics();
  }, [loadPeriodAnalytics]);

  const handleDownloadPeriodPdf = async () => {
    setBusy('pdf');
    try {
      const params = new URLSearchParams({
        granularity,
        format: 'pdf',
        reference_date: referenceDate,
      });
      if (gradeClass) params.set('grade_class', gradeClass);

      await downloadAuthenticatedFile(
        `/api/v1/reports/period-dashboard?${params.toString()}`,
        `dashboard_${granularity}_ces_${referenceDate}.pdf`
      );
    } finally {
      setBusy(null);
    }
  };

  const handleDownloadClosingByClassPdf = async () => {
    setBusy('closing');
    try {
      await downloadAuthenticatedFile(
        `/api/v1/reports/closing-pdf?target_date=${encodeURIComponent(referenceDate)}`,
        `fechamento_diario_turmas_ces_${referenceDate}.pdf`
      );
    } finally {
      setBusy(null);
    }
  };

  const handleDownloadAuditXlsx = async () => {
    if (!data) return;
    setBusy('xlsx');
    try {
      const params = new URLSearchParams({
        format: 'xlsx',
        start_date: data.start_date,
        end_date: data.end_date,
      });
      if (gradeClass) params.set('grade_class', gradeClass);

      await downloadAuthenticatedFile(
        `/api/v1/reports/export?${params.toString()}`,
        `auditoria_${granularity}_ces_${data.start_date}_${data.end_date}.xlsx`
      );
    } finally {
      setBusy(null);
    }
  };

  const handleDownloadPbids = async () => {
    setBusy('pbids');
    try {
      await downloadAuthenticatedFile(
        `/api/v1/bi/powerbi.pbids?days=${daysForBi}&public_origin=${encodeURIComponent(
          window.location.origin
        )}`,
        'Portaria_CES_Sarom.pbids'
      );
    } finally {
      setBusy(null);
    }
  };

  const copyBiUrl = async () => {
    await navigator.clipboard.writeText(biUrl);
    setCopied(true);
    setTimeout(() => setCopied(false), 2500);
  };

  const maxSeriesVal = Math.max(
    1,
    ...(data?.series || []).flatMap((s) => [s.entries, s.exits])
  );

  const granularityNamePt =
    GRANULARITY_TABS.find((t) => t.id === granularity)?.label || 'Período';

  return (
    <div className="space-y-5 sm:space-y-8">
      {/* Cabeçalho + Seletores de Período e Turma */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3.5 sm:gap-4">
        <div>
          <p className="text-xs font-medium text-slate-500">
            {data
              ? `${data.period_label} (${formatDateOnlyBR(
                  data.start_date
                )} a ${formatDateOnlyBR(data.end_date)})`
              : 'Consolidação Executiva & Business Intelligence'}
          </p>
          <h1 className="text-xl sm:text-2xl font-bold tracking-tight text-slate-900 mt-1">
            Dashboards & Relatórios ({granularityNamePt})
          </h1>
        </div>

        <div className="flex flex-col sm:flex-row sm:flex-wrap items-stretch sm:items-center gap-2 sm:gap-2.5">
          {/* Segmented Control: Diário | Semanal | Mensal | Anual */}
          <div className="grid grid-cols-4 sm:inline-flex rounded-xl bg-slate-100/90 p-1 gap-1">
            {GRANULARITY_TABS.map((tab) => (
              <button
                key={tab.id}
                onClick={() => setGranularity(tab.id)}
                className={`rounded-lg px-2 sm:px-3.5 py-2 sm:py-1.5 text-xs font-semibold transition-all text-center touch-manipulation ${
                  granularity === tab.id
                    ? 'bg-white text-slate-900 shadow-2xs'
                    : 'text-slate-500 hover:text-slate-900'
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          <div className="grid grid-cols-1 sm:flex items-center gap-2">
            {/* Filtro opcional por Turma */}
            <select
              value={gradeClass}
              onChange={(e) => setGradeClass(e.target.value)}
              className="w-full sm:w-auto min-h-[44px] sm:min-h-0 rounded-xl bg-white border border-slate-200 px-3 py-2 text-base sm:text-xs font-semibold text-slate-700 focus:border-slate-400 focus:outline-none"
            >
              <option value="">Todas as Turmas</option>
              {SCHOOL_STAGES.map((stage) => (
                <optgroup key={stage.id} label={stage.label}>
                  {stage.classes.map((cls) => (
                    <option key={cls} value={cls}>
                      {cls}
                    </option>
                  ))}
                </optgroup>
              ))}
            </select>

            {/* Data de Referência */}
            <div className="min-h-[44px] sm:min-h-0 inline-flex items-center gap-2 bg-white border border-slate-200 rounded-xl px-3 py-1.5">
              <Calendar className="h-4 w-4 sm:h-3.5 sm:w-3.5 text-slate-400 shrink-0" />
              <input
                type="date"
                value={referenceDate}
                onChange={(e) => setReferenceDate(e.target.value)}
                title="Escolha uma data dentro da semana, mês ou ano desejado"
                className="w-full text-base sm:text-xs font-semibold text-slate-800 focus:outline-none bg-transparent"
              />
            </div>
          </div>
        </div>
      </div>

      {/* =================================================================== */}
      {/* 1. KPIs EXECUTIVOS DO PERÍODO SELECIONADO                           */}
      {/* =================================================================== */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4">
        <div className="bg-white rounded-2xl border border-slate-200/80 p-4 sm:p-5">
          <p className="text-xs font-medium text-slate-500">
            Frequência média
          </p>
          <p className="mt-1.5 sm:mt-2 text-2xl sm:text-3xl font-bold tracking-tight text-slate-900 tabular-nums">
            {data?.avg_attendance_rate ?? 0}%
          </p>
          <p className="mt-1 text-[11px] sm:text-xs text-slate-400">
            em {data?.school_days_in_period ?? 0} dia(s) letivo(s)
          </p>
        </div>

        <div className="bg-white rounded-2xl border border-slate-200/80 p-4 sm:p-5">
          <p className="text-xs font-medium text-slate-500">
            Entradas no período
          </p>
          <p className="mt-1.5 sm:mt-2 text-2xl sm:text-3xl font-bold tracking-tight text-slate-900 tabular-nums">
            {data?.total_entries ?? 0}
          </p>
          <p className="mt-1 text-[11px] sm:text-xs text-slate-400">
            {data?.total_active_students ?? 0} alunos ativos
          </p>
        </div>

        <div className="bg-white rounded-2xl border border-slate-200/80 p-4 sm:p-5">
          <p className="text-xs font-medium text-slate-500">
            Saídas no período
          </p>
          <p className="mt-1.5 sm:mt-2 text-2xl sm:text-3xl font-bold tracking-tight text-slate-900 tabular-nums">
            {data?.total_exits ?? 0}
          </p>
          <p className="mt-1 text-[11px] sm:text-xs text-slate-400">
            {data?.total_offline_synced ?? 0} sync offline
          </p>
        </div>

        <div className="bg-white rounded-2xl border border-slate-200/80 p-4 sm:p-5">
          <p className="text-xs font-medium text-slate-500">
            Acessos sem cartão
          </p>
          <p className="mt-1.5 sm:mt-2 text-2xl sm:text-3xl font-bold tracking-tight text-slate-900 tabular-nums">
            {data?.total_manual_forgot_card ?? 0}
          </p>
          <p className="mt-1 text-[11px] sm:text-xs text-slate-400">
            {data?.total_blocked_early_exits ?? 0} enganos bloqueados
          </p>
        </div>
      </div>

      {/* =================================================================== */}
      {/* 2. GRÁFICO ADAPTATIVO + FREQUÊNCIA POR TURMA                        */}
      {/* =================================================================== */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 sm:gap-6">
        <div className="lg:col-span-7 bg-white rounded-2xl border border-slate-200/80 p-4 sm:p-6 flex flex-col justify-between">
          <div>
            <div className="flex flex-wrap items-center justify-between gap-2 mb-5 sm:mb-6">
              <div>
                <h3 className="text-sm font-bold sm:font-semibold text-slate-900">
                  Evolução de Movimentações — {data?.period_label}
                </h3>
                <p className="text-xs text-slate-400 mt-0.5">
                  {granularity === 'daily'
                    ? 'Distribuição hora a hora no dia'
                    : granularity === 'weekly'
                    ? 'Comparativo de segunda a sábado'
                    : granularity === 'monthly'
                    ? 'Volume diário ao longo do mês (arraste p/ o lado)'
                    : 'Consolidado mês a mês (Janeiro a Dezembro)'}
                </p>
              </div>
              <div className="flex items-center gap-4 text-xs font-medium text-slate-600">
                <span className="inline-flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded-xs bg-ces-green" /> Entradas
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded-xs bg-sky-500" /> Saídas
                </span>
              </div>
            </div>

            {loading ? (
              <div className="h-52 flex items-center justify-center text-xs text-slate-400">
                Consolidando período...
              </div>
            ) : (
              <div className="h-52 flex items-end gap-2 border-b border-slate-100 pb-2 overflow-x-auto no-scrollbar">
                {(data?.series || []).map((pt) => {
                  const ePct = Math.round((pt.entries / maxSeriesVal) * 100);
                  const xPct = Math.round((pt.exits / maxSeriesVal) * 100);
                  return (
                    <div
                      key={pt.label}
                      className={`flex-1 ${
                        granularity === 'monthly' ? 'min-w-[36px]' : 'min-w-[30px]'
                      } flex flex-col items-center group`}
                      title={`${pt.label}: ${pt.entries} entradas, ${pt.exits} saídas (${pt.attendance_rate}% freq.)`}
                    >
                      <div className="w-full h-36 flex items-end justify-center gap-1">
                        <div
                          style={{
                            height: `${pt.entries ? Math.max(ePct, 8) : 2}%`,
                          }}
                          className={`w-2.5 rounded-t transition-all ${
                            pt.entries
                              ? 'bg-ces-green group-hover:bg-ces-greenDark'
                              : 'bg-slate-100'
                          }`}
                        />
                        <div
                          style={{
                            height: `${pt.exits ? Math.max(xPct, 8) : 2}%`,
                          }}
                          className={`w-2.5 rounded-t transition-all ${
                            pt.exits
                              ? 'bg-sky-500 group-hover:bg-sky-600'
                              : 'bg-slate-100'
                          }`}
                        />
                      </div>
                      <span className="mt-2 text-[11px] font-medium text-slate-500 whitespace-nowrap">
                        {pt.label}
                      </span>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {data && data.top_forgot_card_students.length > 0 && (
            <div className="mt-5 pt-4 border-t border-slate-100">
              <p className="text-xs font-semibold text-slate-700 mb-2">
                Alunos com mais acessos sem cartão neste período
              </p>
              <div className="flex flex-wrap gap-1.5 sm:gap-2">
                {data.top_forgot_card_students.map((st) => (
                  <span
                    key={st.student_id}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-slate-50 border border-slate-200/80 px-2.5 py-1 text-xs text-slate-700"
                  >
                    <span className="font-medium">{st.full_name}</span>
                    <span className="text-slate-400">({st.grade_class})</span>
                    <strong className="text-amber-700">
                      {st.forgot_card_count}x
                    </strong>
                  </span>
                ))}
              </div>
            </div>
          )}
        </div>

        {/* Frequência Consolidada por Turma */}
        <div className="lg:col-span-5 bg-white rounded-2xl border border-slate-200/80 p-4 sm:p-6">
          <div className="flex items-center justify-between mb-4 sm:mb-5">
            <div>
              <h3 className="text-sm font-bold sm:font-semibold text-slate-900">
                Frequência Média por Turma
              </h3>
              <p className="text-xs text-slate-400 mt-0.5">
                Desempenho acumulado em {data?.period_label}
              </p>
            </div>
          </div>

          <div className="space-y-3.5 max-h-72 overflow-y-auto pr-1">
            {!data || data.class_breakdown.length === 0 ? (
              <p className="text-xs text-slate-400 py-8 text-center">
                Sem dados para as turmas selecionadas.
              </p>
            ) : (
              data.class_breakdown.map((cls) => (
                <div key={cls.grade_class}>
                  <div className="flex items-center justify-between text-xs mb-1.5">
                    <span className="font-semibold text-slate-800">
                      {cls.grade_class}
                    </span>
                    <span className="text-slate-500">
                      {cls.avg_attendance_rate}% ({cls.total_attendances} pres.)
                    </span>
                  </div>
                  <div className="h-2 sm:h-1.5 w-full rounded-full bg-slate-100 overflow-hidden">
                    <div
                      style={{
                        width: `${Math.min(100, cls.avg_attendance_rate)}%`,
                      }}
                      className="h-full rounded-full bg-ces-green transition-all"
                    />
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      </div>

      {/* =================================================================== */}
      {/* 2.5. ALUNOS QUE ESQUECERAM O CARTÃO 3x OU MAIS NOS ÚLTIMOS 30 DIAS  */}
      {/* =================================================================== */}
      <section className="bg-white rounded-2xl border border-slate-200/80 overflow-hidden">
        <div className="p-4 sm:px-6 sm:py-4 border-b border-slate-100 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <div className="flex items-start sm:items-center gap-2.5">
            <div className="h-9 w-9 rounded-xl bg-amber-50 border border-amber-200/80 text-amber-700 flex items-center justify-center shrink-0">
              <AlertTriangle className="h-4 w-4" />
            </div>
            <div>
              <h3 className="text-sm font-bold text-slate-900">
                Acompanhamento de Esquecimento Recorrente de Cartão (3x ou mais em 30 dias)
              </h3>
              <p className="text-xs text-slate-500 mt-0.5">
                Lista automática para orientação aos responsáveis (contabiliza registros sem cartão na Portaria e nas 14 Salas).
              </p>
            </div>
          </div>
          <span className="self-start sm:self-auto rounded-full bg-amber-50 border border-amber-200 px-3 py-1 text-xs font-bold text-amber-900">
            {frequentForgot.length} aluno(s) em alerta
          </span>
        </div>

        {frequentForgot.length === 0 ? (
          <p className="py-10 px-4 text-center text-xs text-slate-400">
            Nenhum aluno acumulou 3 ou mais esquecimentos de cartão nos últimos 30 dias até {formatDateOnlyBR(referenceDate)}.
          </p>
        ) : (
          <div className="divide-y divide-slate-100">
            {frequentForgot.map((st) => (
              <div
                key={st.student_id}
                className="p-4 sm:px-6 sm:py-3.5 flex flex-col md:flex-row md:items-center justify-between gap-3 hover:bg-slate-50/60"
              >
                <div className="space-y-1 min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-bold text-slate-900">
                      {st.full_name}
                    </span>
                    <span className="rounded-md bg-slate-100 px-2 py-0.5 text-xs font-semibold text-slate-700">
                      {st.grade_class}
                    </span>
                    <span className="rounded-full bg-amber-100 px-2.5 py-0.5 text-xs font-extrabold text-amber-900">
                      {st.days_count} dias sem cartão
                    </span>
                  </div>
                  <p className="text-xs text-slate-500">
                    Datas recentes:{' '}
                    <span className="font-mono">
                      {st.dates
                        .slice(0, 5)
                        .map((d) => formatDateOnlyBR(d))
                        .join(', ')}
                    </span>
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-2 text-xs">
                  {st.guardians.length > 0 ? (
                    st.guardians.map((g, idx) => (
                      <span
                        key={idx}
                        className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-50/70 border border-emerald-200 px-3 py-1.5 font-semibold text-emerald-900"
                      >
                        <Phone className="h-3.5 w-3.5 text-emerald-700" />
                        <span>
                          {g.name}: <strong className="font-mono">{g.phone}</strong>
                        </span>
                      </span>
                    ))
                  ) : (
                    <span className="text-slate-400 italic">
                      Sem telefone de responsável cadastrado
                    </span>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* =================================================================== */}
      {/* 3. EXPORTAÇÃO EXECUTIVA DO PERÍODO & CONECTOR POWER BI              */}
      {/* =================================================================== */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5 sm:gap-4">
        <div className="bg-white rounded-2xl border border-slate-200/80 p-5 sm:p-6 flex flex-col justify-between">
          <div>
            <div className="h-9 w-9 rounded-xl bg-amber-50 text-amber-700 flex items-center justify-center">
              <FileText className="h-4 w-4" />
            </div>
            <h3 className="text-sm font-bold sm:font-semibold text-slate-900 mt-3.5 sm:mt-4">
              Fechamento Diário por Turma (18h)
            </h3>
            <p className="text-xs text-slate-500 mt-1 leading-relaxed">
              PDF de fechamento de <strong>{formatDateOnlyBR(referenceDate)}</strong> com faltas, atrasos, sem cartão, saídas autorizadas e não registradas.
            </p>
          </div>
          <button
            onClick={handleDownloadClosingByClassPdf}
            disabled={busy !== null}
            className="mt-4 sm:mt-5 w-full min-h-[44px] sm:min-h-0 rounded-xl bg-amber-600 px-4 py-2.5 text-xs font-bold text-white hover:bg-amber-700 transition-colors disabled:opacity-50 touch-manipulation"
          >
            {busy === 'closing'
              ? 'Gerando Fechamento...'
              : `Baixar Fechamento (${formatDateOnlyBR(referenceDate)})`}
          </button>
        </div>
        <div className="bg-white rounded-2xl border border-slate-200/80 p-5 sm:p-6 flex flex-col justify-between">
          <div>
            <div className="h-9 w-9 rounded-xl bg-ces-greenLight text-ces-green flex items-center justify-center">
              <FileText className="h-4 w-4" />
            </div>
            <h3 className="text-sm font-bold sm:font-semibold text-slate-900 mt-3.5 sm:mt-4">
              Dashboard {granularityNamePt} em PDF
            </h3>
            <p className="text-xs text-slate-500 mt-1 leading-relaxed">
              Relatório executivo A4 paisagem de <strong>{data?.period_label}</strong> com logo CES, gráficos vetoriais e consolidado por turma.
            </p>
          </div>
          <button
            onClick={handleDownloadPeriodPdf}
            disabled={busy !== null}
            className="mt-4 sm:mt-5 w-full min-h-[44px] sm:min-h-0 rounded-xl bg-slate-900 px-4 py-2.5 text-xs font-bold text-white hover:bg-slate-800 transition-colors disabled:opacity-50 touch-manipulation"
          >
            {busy === 'pdf'
              ? 'Gerando PDF...'
              : `Baixar Dashboard PDF (${granularityNamePt})`}
          </button>
        </div>

        <div className="bg-white rounded-2xl border border-slate-200/80 p-5 sm:p-6 flex flex-col justify-between">
          <div>
            <div className="h-9 w-9 rounded-xl bg-emerald-50 text-emerald-700 flex items-center justify-center">
              <FileSpreadsheet className="h-4 w-4" />
            </div>
            <h3 className="text-sm font-bold sm:font-semibold text-slate-900 mt-3.5 sm:mt-4">
              Planilha de Auditoria (.xlsx)
            </h3>
            <p className="text-xs text-slate-500 mt-1 leading-relaxed">
              Planilha tabular limpa com cabeçalhos fixos, autofiltros nativos, observações e frequência por aluno do período.
            </p>
          </div>
          <button
            onClick={handleDownloadAuditXlsx}
            disabled={busy !== null || !data}
            className="mt-4 sm:mt-5 w-full min-h-[44px] sm:min-h-0 rounded-xl bg-ces-green px-4 py-2.5 text-xs font-bold text-white hover:bg-ces-greenDark transition-colors disabled:opacity-50 touch-manipulation"
          >
            {busy === 'xlsx'
              ? 'Gerando Planilha...'
              : `Baixar Auditoria Excel (${granularityNamePt})`}
          </button>
        </div>

        <div className="bg-white rounded-2xl border border-slate-200/80 p-5 sm:p-6 flex flex-col justify-between">
          <div>
            <div className="h-9 w-9 rounded-xl bg-amber-50 text-amber-600 flex items-center justify-center">
              <Database className="h-4 w-4" />
            </div>
            <h3 className="text-sm font-bold sm:font-semibold text-slate-900 mt-3.5 sm:mt-4">
              Conector Microsoft Power BI
            </h3>
            <p className="text-xs text-slate-500 mt-1 leading-relaxed">
              Arquivo <code className="font-mono">.pbids</code> oficial para abrir no Power BI Desktop conectado ao modelo estrela ({daysForBi} dias).
            </p>
          </div>
          <div className="mt-4 sm:mt-5 flex gap-2">
            <button
              onClick={handleDownloadPbids}
              disabled={busy !== null}
              className="flex-1 min-h-[44px] sm:min-h-0 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2.5 text-xs font-bold text-slate-900 hover:bg-slate-100 transition-colors disabled:opacity-50 touch-manipulation"
            >
              {busy === 'pbids' ? 'Baixando...' : 'Baixar .PBIDS'}
            </button>
            <button
              onClick={copyBiUrl}
              title="Copiar URL da Fonte Web para Power BI / Power Query"
              className="min-h-[44px] sm:min-h-0 inline-flex items-center gap-1.5 rounded-xl border border-slate-200 px-3.5 py-2.5 text-xs font-semibold text-slate-600 hover:bg-slate-50 touch-manipulation"
            >
              {copied ? (
                <Check className="h-3.5 w-3.5 text-emerald-600" />
              ) : (
                <Copy className="h-3.5 w-3.5" />
              )}
              <span>{copied ? 'Copiado' : 'URL'}</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

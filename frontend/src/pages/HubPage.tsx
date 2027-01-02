import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowRight,
  BarChart3,
  BookOpenCheck,
  Building2,
  CalendarDays,
  CheckCircle2,
  Clock,
  Download,
  FileSpreadsheet,
  RefreshCw,
  Settings,
  ShieldCheck,
  Users,
} from 'lucide-react';
import {
  apiRequest,
  downloadAuthenticatedFile,
  getStoredUser,
} from '../lib/api';
import { ClassroomSummary, DashboardSummary, User } from '../types';

const secondaryShortcuts = [
  {
    to: '/alunos',
    label: 'Alunos e Cartões',
    shortDesc: 'Pastas por turma e vínculo RFID',
    desc: 'Pastas por turma, importação CSV e vínculo RFID',
    icon: Users,
    accent: 'bg-emerald-50 text-emerald-700 border-emerald-200/70',
  },
  {
    to: '/analytics',
    label: 'Dashboards e BI',
    shortDesc: 'Indicadores, PDF e Power BI',
    desc: 'Indicadores por período, PDF e conector Power BI',
    icon: BarChart3,
    accent: 'bg-sky-50 text-sky-700 border-sky-200/70',
  },
  {
    to: '/relatorios',
    label: 'Auditoria e Excel',
    shortDesc: 'Histórico completo e .XLSX',
    desc: 'Histórico completo de passagens e exportação Excel',
    icon: FileSpreadsheet,
    accent: 'bg-amber-50 text-amber-700 border-amber-200/70',
  },
  {
    to: '/configuracoes',
    label: 'Configurações',
    shortDesc: 'Contas, leitores e avisos',
    desc: 'Perfis da diretoria e salas, leitores e avisos',
    icon: Settings,
    accent: 'bg-slate-100 text-slate-700 border-slate-200/80',
  },
];

export function HubPage() {
  const user = getStoredUser<User>();
  const [gateSummary, setGateSummary] = useState<DashboardSummary | null>(null);
  const [classSummary, setClassSummary] = useState<ClassroomSummary | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [downloadingClosing, setDownloadingClosing] = useState(false);

  const loadOverview = useCallback(async () => {
    setRefreshing(true);
    try {
      const [g, c] = await Promise.all([
        apiRequest<DashboardSummary>('/api/v1/dashboard/today').catch(() => null),
        apiRequest<ClassroomSummary>('/api/v1/salas/resumo').catch(() => null),
      ]);
      if (g) setGateSummary(g);
      if (c) setClassSummary(c);
    } finally {
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    loadOverview();
  }, [loadOverview]);

  const handleDownloadClosingPdf = async () => {
    setDownloadingClosing(true);
    try {
      const dt = gateSummary?.school_date || 'hoje';
      await downloadAuthenticatedFile(
        '/api/v1/reports/closing-pdf',
        `fechamento_diario_turmas_ces_${dt}.pdf`
      );
    } finally {
      setDownloadingClosing(false);
    }
  };

  const rawDateLabel = new Date().toLocaleDateString('pt-BR', {
    weekday: 'long',
    day: '2-digit',
    month: 'long',
    year: 'numeric',
  });
  const todayLabel =
    rawDateLabel.charAt(0).toUpperCase() + rawDateLabel.slice(1);

  const firstName = (user?.full_name || 'Diretoria').split(' ')[0];

  const totalStudents = gateSummary?.total_active_students;
  const insideCount = gateSummary?.currently_inside_count;
  const attendanceRate = gateSummary?.attendance_rate_today ?? 0;
  const classPresences = classSummary?.presencas_validas_hoje;
  const activeRooms = classSummary?.total_salas_ativas ?? 14;
  const sigaSynced = classSummary?.siga_sincronizados;
  const sigaPending = classSummary?.siga_pendentes ?? 0;

  const unknownCards = gateSummary?.unknown_cards_today ?? 0;
  const blockedExits = gateSummary?.blocked_early_exits_today ?? 0;
  const missingInClass = classSummary?.missing_in_classroom_alerts.length ?? 0;
  const overdueClasses = classSummary?.classes_without_attendance?.length ?? 0;
  const sigaFailed = classSummary?.siga_falhas ?? 0;
  const totalAlerts =
    unknownCards + blockedExits + missingInClass + overdueClasses + sigaFailed;

  return (
    <div className="space-y-5 sm:space-y-7">
      {/* =================================================================== */}
      {/* PAINEL EXECUTIVO SUPERIOR — CLEAN INSTITUTIONAL WHITE CARD          */}
      {/* =================================================================== */}
      <section className="relative rounded-2xl sm:rounded-3xl bg-white border border-slate-200/90 shadow-xs overflow-hidden">
        {/* Barra superior de identidade institucional CES Sarom */}
        <div className="h-1.5 w-full bg-gradient-to-r from-[#14532D] via-emerald-600 to-amber-500" />

        <div className="p-4 sm:p-7 lg:p-8 space-y-5 sm:space-y-6">
          {/* Linha 1: Identidade (sem borda/caixa na logo), Data, Status e Ações */}
          <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
            <div className="flex items-center gap-3.5 sm:gap-4 min-w-0">
              <img
                src="/logo-ces.png"
                alt="CES Sarom"
                className="h-11 sm:h-12 w-auto object-contain shrink-0"
              />

              <div className="min-w-0 space-y-1 border-l border-slate-200 pl-3.5 sm:pl-4">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 border border-emerald-200/80 px-2.5 py-0.5 text-[11px] font-bold text-emerald-900">
                    <span className="h-1.5 w-1.5 rounded-full bg-emerald-600" />
                    Painel da Diretoria • Olá, {firstName}
                  </span>

                  <span className="inline-flex items-center gap-1 text-xs font-medium text-slate-500">
                    <Clock className="h-3.5 w-3.5 text-slate-400" />
                    {todayLabel}
                  </span>
                </div>

                <h1 className="text-lg sm:text-2xl lg:text-[26px] font-extrabold tracking-tight text-slate-900 leading-tight truncate">
                  Cooperativa Educacional Sarom
                </h1>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2 sm:gap-2.5 self-start lg:self-center">
              {totalAlerts > 0 ? (
                <Link
                  to="/salas/direcao"
                  className="inline-flex items-center gap-1.5 rounded-xl bg-amber-50 border border-amber-300 hover:bg-amber-100 px-3 py-2 text-xs font-bold text-amber-950 transition-colors touch-manipulation"
                >
                  <AlertTriangle className="h-3.5 w-3.5 text-amber-600 shrink-0" />
                  <span>{totalAlerts} atenção(ões) hoje</span>
                </Link>
              ) : (
                <span className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-50 border border-emerald-200 px-3 py-2 text-xs font-semibold text-emerald-900">
                  <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600 shrink-0" />
                  <span>Operação normal</span>
                </span>
              )}

              <button
                type="button"
                onClick={handleDownloadClosingPdf}
                disabled={downloadingClosing}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-slate-50 hover:bg-slate-100 active:bg-slate-200 px-3 py-2 text-xs font-bold text-slate-800 shadow-2xs transition-colors touch-manipulation disabled:opacity-50"
                title="Baixar Relatório PDF de Fechamento Diário por Turma"
              >
                <Download className="h-3.5 w-3.5 text-amber-600 shrink-0" />
                <span>{downloadingClosing ? 'Gerando...' : 'Fechamento PDF'}</span>
              </button>

              <button
                type="button"
                onClick={loadOverview}
                disabled={refreshing}
                aria-label="Atualizar indicadores"
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white hover:bg-slate-50 active:bg-slate-100 px-3 py-2 text-xs font-bold text-slate-700 shadow-2xs transition-colors touch-manipulation disabled:opacity-60"
              >
                <RefreshCw
                  className={`h-3.5 w-3.5 text-emerald-700 ${
                    refreshing ? 'animate-spin' : ''
                  }`}
                />
                <span className="hidden sm:inline">Atualizar</span>
              </button>
            </div>
          </div>

          {/* Linha 2: 4 KPIs Executivos da Escola (contraste reforçado no mobile) */}
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-2.5 sm:gap-4 pt-3.5 border-t border-slate-200/80">
            <div className="rounded-xl bg-slate-100 border border-slate-300/90 sm:bg-slate-100/80 sm:border-slate-200 px-3.5 py-3 sm:p-4 flex flex-col justify-between">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[11px] sm:text-xs font-bold text-slate-600 truncate">
                  Alunos Ativos
                </span>
                <Users className="h-4 w-4 text-slate-500 shrink-0" />
              </div>
              <div className="mt-1.5 sm:mt-2 flex items-baseline justify-between gap-2">
                <strong className="text-2xl sm:text-3xl font-extrabold text-slate-900 tabular-nums">
                  {totalStudents ?? '—'}
                </strong>
                <span className="text-[11px] font-semibold text-slate-500 truncate">
                  matriculados
                </span>
              </div>
            </div>

            <div className="rounded-xl bg-emerald-100/75 border border-emerald-400/80 sm:bg-emerald-50 sm:border-emerald-300/80 px-3.5 py-3 sm:p-4 flex flex-col justify-between">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[11px] sm:text-xs font-bold text-emerald-950 truncate">
                  Na Escola Agora
                </span>
                <ShieldCheck className="h-4 w-4 text-emerald-700 shrink-0" />
              </div>
              <div className="mt-1.5 sm:mt-2 flex items-baseline justify-between gap-2">
                <strong className="text-2xl sm:text-3xl font-extrabold text-emerald-950 tabular-nums">
                  {insideCount ?? '—'}
                </strong>
                <span className="inline-flex items-center rounded-full bg-white border border-emerald-300 px-2 py-0.5 text-[11px] font-bold text-emerald-900 tabular-nums">
                  {attendanceRate}% hoje
                </span>
              </div>
            </div>

            <div className="rounded-xl bg-slate-100 border border-slate-300/90 sm:bg-slate-100/80 sm:border-slate-200 px-3.5 py-3 sm:p-4 flex flex-col justify-between">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[11px] sm:text-xs font-bold text-slate-600 truncate">
                  Leituras em Sala
                </span>
                <BookOpenCheck className="h-4 w-4 text-amber-600 shrink-0" />
              </div>
              <div className="mt-1.5 sm:mt-2 flex items-baseline justify-between gap-2">
                <strong className="text-2xl sm:text-3xl font-extrabold text-slate-900 tabular-nums">
                  {classPresences ?? '—'}
                </strong>
                <span className="text-[11px] font-semibold text-slate-600 truncate">
                  {activeRooms} salas ativas
                </span>
              </div>
            </div>

            <div className="rounded-xl bg-slate-100 border border-slate-300/90 sm:bg-slate-100/80 sm:border-slate-200 px-3.5 py-3 sm:p-4 flex flex-col justify-between">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[11px] sm:text-xs font-bold text-slate-600 truncate">
                  Diário SIGA
                </span>
                <Building2 className="h-4 w-4 text-slate-500 shrink-0" />
              </div>
              <div className="mt-1.5 sm:mt-2 flex items-baseline justify-between gap-2">
                <strong className="text-2xl sm:text-3xl font-extrabold text-slate-900 tabular-nums">
                  {sigaSynced ?? '—'}
                </strong>
                <span
                  className={`text-[11px] font-bold truncate ${
                    sigaFailed > 0
                      ? 'text-rose-700'
                      : sigaPending > 0
                      ? 'text-amber-700'
                      : 'text-emerald-700'
                  }`}
                >
                  {sigaFailed > 0
                    ? `${sigaFailed} falha(s)`
                    : sigaPending > 0
                    ? `${sigaPending} na fila`
                    : 'sincronizado'}
                </span>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* =================================================================== */}
      {/* 2 MÓDULOS OPERACIONAIS PRINCIPAIS                                   */}
      {/* =================================================================== */}
      <div className="space-y-2.5">
        <div className="flex items-center justify-between px-0.5">
          <h2 className="text-xs font-extrabold uppercase tracking-wider text-slate-600">
            Módulos Operacionais em Tempo Real
          </h2>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 sm:gap-7">
          {/* Card 1: Controle de Portaria */}
          <div className="bg-white rounded-2xl border border-slate-300/90 sm:border-l-[6px] sm:border-l-emerald-600 shadow-sm hover:shadow-md transition-all flex flex-col justify-between overflow-hidden">
            <div className="h-1.5 w-full bg-emerald-600 sm:hidden" />
            <Link
              to="/portaria"
              className="group p-4 sm:p-7 lg:p-8 flex-1 flex flex-col justify-between gap-4 sm:gap-6 active:bg-slate-50/60 transition-colors touch-manipulation"
            >
              <div className="space-y-4 sm:space-y-5">
                <div className="flex items-start justify-between gap-3">
                  <div className="flex items-center gap-3 sm:gap-3.5 min-w-0">
                    <div className="h-11 w-11 sm:h-12 sm:w-12 rounded-2xl bg-emerald-50 border border-emerald-200 text-emerald-700 flex items-center justify-center shrink-0">
                      <ShieldCheck className="h-5 w-5 sm:h-6 sm:w-6" />
                    </div>
                    <div className="min-w-0">
                      <h3 className="text-lg sm:text-2xl font-extrabold text-slate-900 group-hover:text-emerald-700 transition-colors truncate">
                        Controle de Portaria
                      </h3>
                      <p className="text-xs sm:text-sm text-slate-600 mt-0.5 leading-snug">
                        Entradas, saídas autorizadas e acesso sem cartão
                      </p>
                    </div>
                  </div>

                  <span className="h-9 w-9 rounded-xl bg-emerald-700 text-white flex items-center justify-center group-hover:bg-emerald-800 transition-all shrink-0 shadow-xs">
                    <ArrowRight className="h-4 w-4" />
                  </span>
                </div>

                {/* 3 Métricas Alinhadas */}
                <div className="grid grid-cols-3 gap-2 sm:gap-3.5">
                  <div className="rounded-xl bg-slate-50 border border-slate-200 p-3 sm:p-4 flex flex-col justify-between">
                    <span className="block text-[11px] sm:text-xs font-semibold text-slate-600 truncate">
                      Entradas
                    </span>
                    <span className="mt-1 sm:mt-1.5 block text-2xl sm:text-3xl lg:text-4xl font-extrabold text-slate-900 tabular-nums">
                      {gateSummary?.entries_today ?? '—'}
                    </span>
                  </div>

                  <div className="rounded-xl bg-emerald-50 border border-emerald-200 p-3 sm:p-4 flex flex-col justify-between">
                    <span className="block text-[11px] sm:text-xs font-bold text-emerald-900 truncate">
                      Presentes
                    </span>
                    <span className="mt-1 sm:mt-1.5 block text-2xl sm:text-3xl lg:text-4xl font-extrabold text-emerald-900 tabular-nums">
                      {gateSummary?.currently_inside_count ?? '—'}
                    </span>
                  </div>

                  <div className="rounded-xl bg-slate-50 border border-slate-200 p-3 sm:p-4 flex flex-col justify-between">
                    <span className="block text-[11px] sm:text-xs font-semibold text-slate-600 truncate">
                      Saídas
                    </span>
                    <span className="mt-1 sm:mt-1.5 block text-2xl sm:text-3xl lg:text-4xl font-extrabold text-slate-900 tabular-nums">
                      {gateSummary?.exits_today ?? '—'}
                    </span>
                  </div>
                </div>
              </div>

              <div>
                {unknownCards > 0 || blockedExits > 0 ? (
                  <div className="flex items-center gap-2.5 text-xs sm:text-sm font-semibold text-amber-950 bg-amber-50 border border-amber-200 rounded-xl px-3.5 py-2.5 sm:px-4 sm:py-3">
                    <AlertTriangle className="h-4 w-4 shrink-0 text-amber-600" />
                    <span className="line-clamp-2">
                      {unknownCards > 0 ? `${unknownCards} cartão(ões) sem vínculo` : ''}
                      {unknownCards > 0 && blockedExits > 0 ? ' • ' : ''}
                      {blockedExits > 0 ? `${blockedExits} saída(s) bloqueada(s)` : ''}
                    </span>
                  </div>
                ) : (
                  <div className="flex items-center gap-2.5 text-xs sm:text-sm font-medium text-emerald-900 bg-emerald-50/70 border border-emerald-200 rounded-xl px-3.5 py-2.5 sm:px-4 sm:py-3">
                    <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
                    <span>Operação da portaria sem pendências.</span>
                  </div>
                )}
              </div>
            </Link>

            <div className="bg-slate-50 border-t border-slate-200/80 px-4 sm:px-7 py-2.5 flex items-center justify-between text-xs">
              <span className="text-slate-600 font-medium">
                Fechamento automático: <strong className="text-slate-800">23:59</strong>
              </span>
              <Link
                to="/portaria"
                className="inline-flex items-center gap-1 font-bold text-[#14532D] hover:underline py-0.5"
              >
                <span>Abrir Portaria</span>
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </div>
          </div>

          {/* Card 2: Frequência nas Salas */}
          <div className="bg-white rounded-2xl border border-slate-300/90 sm:border-l-[6px] sm:border-l-amber-500 shadow-sm hover:shadow-md transition-all flex flex-col justify-between overflow-hidden">
            <div className="h-1.5 w-full bg-amber-500 sm:hidden" />
            <Link
              to="/salas"
              className="group p-4 sm:p-7 lg:p-8 flex-1 flex flex-col justify-between gap-4 sm:gap-6 active:bg-slate-50/60 transition-colors touch-manipulation"
            >
              <div className="space-y-4 sm:space-y-5">
                <div className="flex items-start justify-between gap-3">
                  <div className="flex items-center gap-3 sm:gap-3.5 min-w-0">
                    <div className="h-11 w-11 sm:h-12 sm:w-12 rounded-2xl bg-amber-50 border border-amber-200 text-amber-700 flex items-center justify-center shrink-0">
                      <BookOpenCheck className="h-5 w-5 sm:h-6 sm:w-6" />
                    </div>
                    <div className="min-w-0">
                      <h3 className="text-lg sm:text-2xl font-extrabold text-slate-900 group-hover:text-amber-700 transition-colors truncate">
                        Frequência nas Salas
                      </h3>
                      <p className="text-xs sm:text-sm text-slate-600 mt-0.5 leading-snug">
                        Chamada por turma, grade horária e SIGA
                      </p>
                    </div>
                  </div>

                  <span className="h-9 w-9 rounded-xl bg-amber-600 text-white flex items-center justify-center group-hover:bg-amber-700 transition-all shrink-0 shadow-xs">
                    <ArrowRight className="h-4 w-4" />
                  </span>
                </div>

                {/* 3 Métricas Alinhadas */}
                <div className="grid grid-cols-3 gap-2 sm:gap-3.5">
                  <div className="rounded-xl bg-slate-50 border border-slate-200 p-3 sm:p-4 flex flex-col justify-between">
                    <span className="block text-[11px] sm:text-xs font-semibold text-slate-600 truncate">
                      Em aula
                    </span>
                    <span className="mt-1 sm:mt-1.5 block text-2xl sm:text-3xl lg:text-4xl font-extrabold text-slate-900 tabular-nums">
                      {classPresences ?? '—'}
                    </span>
                  </div>

                  <div className="rounded-xl bg-amber-50 border border-amber-200 p-3 sm:p-4 flex flex-col justify-between">
                    <span className="block text-[11px] sm:text-xs font-bold text-amber-900 truncate">
                      Atrasos
                    </span>
                    <span className="mt-1 sm:mt-1.5 block text-2xl sm:text-3xl lg:text-4xl font-extrabold text-amber-800 tabular-nums">
                      {classSummary?.atrasos_hoje ?? '—'}
                    </span>
                  </div>

                  <div className="rounded-xl bg-slate-50 border border-slate-200 p-3 sm:p-4 flex flex-col justify-between">
                    <span className="block text-[11px] sm:text-xs font-semibold text-slate-600 truncate">
                      SIGA OK
                    </span>
                    <span className="mt-1 sm:mt-1.5 block text-2xl sm:text-3xl lg:text-4xl font-extrabold text-slate-900 tabular-nums">
                      {sigaSynced ?? '—'}
                    </span>
                  </div>
                </div>
              </div>

              <div>
                {overdueClasses > 0 || missingInClass > 0 || sigaFailed > 0 ? (
                  <div className="flex items-center gap-2.5 text-xs sm:text-sm font-semibold text-amber-950 bg-amber-50 border border-amber-200 rounded-xl px-3.5 py-2.5 sm:px-4 sm:py-3">
                    <AlertTriangle className="h-4 w-4 shrink-0 text-amber-600" />
                    <span className="line-clamp-2">
                      {overdueClasses > 0
                        ? `${overdueClasses} aula(s) encerrada(s) sem chamada`
                        : ''}
                      {overdueClasses > 0 && (missingInClass > 0 || sigaFailed > 0)
                        ? ' • '
                        : ''}
                      {missingInClass > 0
                        ? `${missingInClass} aluno(s) na escola sem leitura em sala`
                        : ''}
                      {missingInClass > 0 && sigaFailed > 0 ? ' • ' : ''}
                      {sigaFailed > 0 ? `${sigaFailed} falha(s) no SIGA` : ''}
                    </span>
                  </div>
                ) : (
                  <div className="flex items-center gap-2.5 text-xs sm:text-sm font-medium text-emerald-900 bg-emerald-50/70 border border-emerald-200 rounded-xl px-3.5 py-2.5 sm:px-4 sm:py-3">
                    <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
                    <span>Chamada das salas e fila do SIGA em dia.</span>
                  </div>
                )}
              </div>
            </Link>

            <div className="bg-slate-50 border-t border-slate-200/80 px-4 sm:px-7 py-2.5 flex items-center justify-between gap-2 text-xs">
              <div className="flex items-center gap-3">
                <Link
                  to="/salas/grade"
                  className="inline-flex items-center gap-1 font-semibold text-slate-700 hover:text-slate-900 py-0.5 touch-manipulation"
                >
                  <CalendarDays className="h-3.5 w-3.5 text-amber-600" />
                  <span>Grade</span>
                </Link>
                <span className="text-slate-300">•</span>
                <Link
                  to="/salas/direcao"
                  className="inline-flex items-center gap-1 font-semibold text-slate-700 hover:text-slate-900 py-0.5 touch-manipulation"
                >
                  <Building2 className="h-3.5 w-3.5 text-emerald-700" />
                  <span>Direção</span>
                </Link>
              </div>

              <Link
                to="/salas"
                className="inline-flex items-center gap-1 font-bold text-amber-800 hover:underline py-0.5 shrink-0"
              >
                <span>Abrir Chamada</span>
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </div>
          </div>
        </div>
      </div>

      {/* =================================================================== */}
      {/* ATALHOS DE GESTÃO: GRADE 2x2 COMPACTA NO CELULAR E 4 COL NO DESKTOP */}
      {/* =================================================================== */}
      <div className="space-y-2.5 pt-1">
        <h3 className="text-xs font-extrabold uppercase tracking-wider text-slate-600 px-0.5">
          Gestão Acadêmica, Relatórios e Ajustes
        </h3>

        <div className="grid grid-cols-2 xl:grid-cols-4 gap-3 sm:gap-5">
          {secondaryShortcuts.map((item) => {
            const Icon = item.icon;
            return (
              <Link
                key={item.to}
                to={item.to}
                className="group flex flex-col sm:flex-row sm:items-start justify-between gap-3 sm:gap-4 rounded-2xl border border-slate-300/80 bg-white p-4 sm:p-6 shadow-xs hover:shadow-md active:scale-[0.985] hover:border-slate-400 transition-all touch-manipulation"
              >
                <div className="flex flex-col sm:flex-row sm:items-start gap-2.5 sm:gap-4 min-w-0">
                  <div className="flex items-center justify-between w-full sm:w-auto">
                    <div
                      className={`h-10 w-10 sm:h-11 sm:w-11 rounded-xl border flex items-center justify-center shrink-0 transition-colors ${item.accent}`}
                    >
                      <Icon className="h-5 w-5" />
                    </div>
                    <ArrowRight className="sm:hidden h-4 w-4 text-slate-400 group-hover:text-emerald-700" />
                  </div>

                  <div className="min-w-0">
                    <span className="block text-sm sm:text-base font-bold text-slate-900 group-hover:text-emerald-800 transition-colors leading-snug">
                      {item.label}
                    </span>
                    <span className="sm:hidden block text-[11px] text-slate-600 mt-0.5 leading-snug">
                      {item.shortDesc}
                    </span>
                    <span className="hidden sm:block text-xs text-slate-500 mt-1 leading-relaxed">
                      {item.desc}
                    </span>
                  </div>
                </div>

                <ArrowRight className="hidden sm:block h-4 w-4 text-slate-400 group-hover:text-emerald-700 group-hover:translate-x-0.5 transition-all shrink-0 mt-1" />
              </Link>
            );
          })}
        </div>
      </div>
    </div>
  );
}

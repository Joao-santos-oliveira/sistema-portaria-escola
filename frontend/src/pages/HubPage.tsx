import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowRight,
  BarChart3,
  BookOpenCheck,
  CheckCircle2,
  FileSpreadsheet,
  Settings,
  ShieldCheck,
  Users,
} from 'lucide-react';
import { apiRequest } from '../lib/api';
import { ClassroomSummary, DashboardSummary } from '../types';

const secondaryShortcuts = [
  {
    to: '/alunos',
    label: 'Alunos e Cartões',
    desc: 'Pastas por turma, importação CSV e vínculo RFID',
    icon: Users,
  },
  {
    to: '/analytics',
    label: 'Dashboards e BI',
    desc: 'Indicadores por período, PDF e conector Power BI',
    icon: BarChart3,
  },
  {
    to: '/relatorios',
    label: 'Auditoria e Planilhas',
    desc: 'Histórico completo de passagens e exportação Excel',
    icon: FileSpreadsheet,
  },
  {
    to: '/configuracoes',
    label: 'Configurações e Acessos',
    desc: 'Perfis da diretoria e salas, leitores e avisos',
    icon: Settings,
  },
];

export function HubPage() {
  const [gateSummary, setGateSummary] = useState<DashboardSummary | null>(null);
  const [classSummary, setClassSummary] = useState<ClassroomSummary | null>(null);

  useEffect(() => {
    Promise.all([
      apiRequest<DashboardSummary>('/api/v1/dashboard/today').catch(() => null),
      apiRequest<ClassroomSummary>('/api/v1/salas/resumo').catch(() => null),
    ]).then(([g, c]) => {
      if (g) setGateSummary(g);
      if (c) setClassSummary(c);
    });
  }, []);

  const todayLabel = new Date().toLocaleDateString('pt-BR', {
    weekday: 'long',
    day: '2-digit',
    month: 'long',
    year: 'numeric',
  });

  const unknownCards = gateSummary?.unknown_cards_today ?? 0;
  const blockedExits = gateSummary?.blocked_early_exits_today ?? 0;
  const missingInClass = classSummary?.missing_in_classroom_alerts.length ?? 0;
  const sigaFailed = classSummary?.siga_falhas ?? 0;

  return (
    <div className="space-y-6 sm:space-y-8">
      {/* Cabeçalho */}
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-3 sm:gap-4 border-b border-slate-200 pb-4 sm:pb-6">
        <div>
          <p className="text-xs sm:text-sm font-medium text-slate-500 capitalize">
            {todayLabel}
          </p>
          <h1 className="text-xl sm:text-3xl font-bold tracking-tight text-slate-900 mt-1">
            Cooperativa Educacional Sarom
          </h1>
        </div>
        <div className="grid grid-cols-2 sm:flex sm:items-center gap-2 sm:gap-6 text-xs sm:text-sm text-slate-600">
          <div className="rounded-xl sm:rounded-none bg-white sm:bg-transparent border sm:border-0 border-slate-200/80 px-3 py-2 sm:p-0">
            Alunos ativos:{' '}
            <strong className="text-slate-900 font-bold">
              {gateSummary?.total_active_students ?? '—'}
            </strong>
          </div>
          <div className="rounded-xl sm:rounded-none bg-white sm:bg-transparent border sm:border-0 border-slate-200/80 px-3 py-2 sm:p-0">
            Salas ativas:{' '}
            <strong className="text-slate-900 font-bold">
              {classSummary?.total_salas_ativas ?? 14}
            </strong>
          </div>
        </div>
      </div>

      {/* 2 Cards Principais Inteiros Clicáveis */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 sm:gap-7">
        {/* Card 1: Portaria */}
        <Link
          to="/portaria"
          className="group bg-white rounded-2xl border border-slate-200/90 border-l-[6px] border-l-emerald-600 p-4 sm:p-8 lg:p-9 shadow-xs hover:shadow-md active:scale-[0.995] hover:border-slate-300 transition-all flex flex-col justify-between sm:min-h-[320px] min-w-0 touch-manipulation"
        >
          <div className="space-y-4 sm:space-y-6">
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-center gap-3 sm:gap-3.5 min-w-0">
                <div className="h-10 w-10 sm:h-12 sm:w-12 rounded-xl bg-emerald-50 border border-emerald-200/80 text-emerald-700 flex items-center justify-center shrink-0">
                  <ShieldCheck className="h-5 w-5 sm:h-6 sm:w-6" />
                </div>
                <div className="min-w-0">
                  <h2 className="text-lg sm:text-2xl font-bold text-slate-900 group-hover:text-emerald-700 transition-colors">
                    Controle de Portaria
                  </h2>
                  <p className="text-xs sm:text-sm text-slate-500 mt-0.5 leading-snug">
                    Entradas, saídas em tempo real e acesso nominal sem cartão
                  </p>
                </div>
              </div>
              <ArrowRight className="h-5 w-5 text-slate-400 group-hover:text-emerald-700 group-hover:translate-x-1 transition-all shrink-0 mt-1" />
            </div>

            <div className="grid grid-cols-3 gap-2 sm:gap-4">
              <div className="rounded-xl bg-slate-50 border border-slate-200/80 p-3 sm:p-4">
                <span className="block text-[11px] sm:text-xs font-semibold text-slate-500 leading-tight">
                  Entradas hoje
                </span>
                <span className="mt-1 sm:mt-1.5 block text-xl sm:text-3xl lg:text-4xl font-bold text-slate-900 tabular-nums">
                  {gateSummary?.entries_today ?? '—'}
                </span>
              </div>
              <div className="rounded-xl bg-emerald-50/50 border border-emerald-200/70 p-3 sm:p-4">
                <span className="block text-[11px] sm:text-xs font-semibold text-emerald-800 leading-tight">
                  Na escola
                </span>
                <span className="mt-1 sm:mt-1.5 block text-xl sm:text-3xl lg:text-4xl font-bold text-emerald-800 tabular-nums">
                  {gateSummary?.currently_inside_count ?? '—'}
                </span>
              </div>
              <div className="rounded-xl bg-slate-50 border border-slate-200/80 p-3 sm:p-4">
                <span className="block text-[11px] sm:text-xs font-semibold text-slate-500 leading-tight">
                  Saídas hoje
                </span>
                <span className="mt-1 sm:mt-1.5 block text-xl sm:text-3xl lg:text-4xl font-bold text-slate-900 tabular-nums">
                  {gateSummary?.exits_today ?? '—'}
                </span>
              </div>
            </div>
          </div>

          <div className="mt-4 sm:mt-6">
            {unknownCards > 0 || blockedExits > 0 ? (
              <div className="flex items-center gap-2.5 text-xs sm:text-sm font-medium text-amber-900 bg-amber-50 border border-amber-200/90 rounded-xl px-3.5 py-2.5 sm:px-4 sm:py-3">
                <AlertTriangle className="h-4 w-4 shrink-0 text-amber-600" />
                <span>
                  Pendências:{' '}
                  {unknownCards > 0 ? `${unknownCards} cartão(ões) sem vínculo` : ''}
                  {unknownCards > 0 && blockedExits > 0 ? ' • ' : ''}
                  {blockedExits > 0 ? `${blockedExits} saída(s) bloqueada(s)` : ''}
                </span>
              </div>
            ) : (
              <div className="flex items-center gap-2.5 text-xs sm:text-sm font-medium text-emerald-900 bg-emerald-50/60 border border-emerald-200/70 rounded-xl px-3.5 py-2.5 sm:px-4 sm:py-3">
                <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
                <span>Nenhuma pendência na portaria no momento.</span>
              </div>
            )}
          </div>
        </Link>

        {/* Card 2: Frequência nas Salas */}
        <Link
          to="/salas"
          className="group bg-white rounded-2xl border border-slate-200/90 border-l-[6px] border-l-amber-500 p-4 sm:p-8 lg:p-9 shadow-xs hover:shadow-md active:scale-[0.995] hover:border-slate-300 transition-all flex flex-col justify-between sm:min-h-[320px] min-w-0 touch-manipulation"
        >
          <div className="space-y-4 sm:space-y-6">
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-center gap-3 sm:gap-3.5 min-w-0">
                <div className="h-10 w-10 sm:h-12 sm:w-12 rounded-xl bg-amber-50 border border-amber-200/80 text-amber-700 flex items-center justify-center shrink-0">
                  <BookOpenCheck className="h-5 w-5 sm:h-6 sm:w-6" />
                </div>
                <div className="min-w-0">
                  <h2 className="text-lg sm:text-2xl font-bold text-slate-900 group-hover:text-amber-700 transition-colors">
                    Frequência nas Salas
                  </h2>
                  <p className="text-xs sm:text-sm text-slate-500 mt-0.5 leading-snug">
                    Chamada por turma, calendário semanal, direção e SIGA
                  </p>
                </div>
              </div>
              <ArrowRight className="h-5 w-5 text-slate-400 group-hover:text-amber-700 group-hover:translate-x-1 transition-all shrink-0 mt-1" />
            </div>

            <div className="grid grid-cols-3 gap-2 sm:gap-4">
              <div className="rounded-xl bg-slate-50 border border-slate-200/80 p-3 sm:p-4">
                <span className="block text-[11px] sm:text-xs font-semibold text-slate-500 leading-tight">
                  Em aula
                </span>
                <span className="mt-1 sm:mt-1.5 block text-xl sm:text-3xl lg:text-4xl font-bold text-slate-900 tabular-nums">
                  {classSummary?.presencas_validas_hoje ?? '—'}
                </span>
              </div>
              <div className="rounded-xl bg-amber-50/50 border border-amber-200/70 p-3 sm:p-4">
                <span className="block text-[11px] sm:text-xs font-semibold text-amber-800 leading-tight">
                  Atrasos
                </span>
                <span className="mt-1 sm:mt-1.5 block text-xl sm:text-3xl lg:text-4xl font-bold text-amber-700 tabular-nums">
                  {classSummary?.atrasos_hoje ?? '—'}
                </span>
              </div>
              <div className="rounded-xl bg-slate-50 border border-slate-200/80 p-3 sm:p-4">
                <span className="block text-[11px] sm:text-xs font-semibold text-slate-500 leading-tight">
                  Diário SIGA
                </span>
                <span className="mt-1 sm:mt-1.5 block text-xl sm:text-3xl lg:text-4xl font-bold text-slate-900 tabular-nums">
                  {classSummary?.siga_sincronizados ?? '—'}
                </span>
              </div>
            </div>
          </div>

          <div className="mt-4 sm:mt-6">
            {missingInClass > 0 || sigaFailed > 0 ? (
              <div className="flex items-center gap-2.5 text-xs sm:text-sm font-medium text-amber-900 bg-amber-50 border border-amber-200/90 rounded-xl px-3.5 py-2.5 sm:px-4 sm:py-3">
                <AlertTriangle className="h-4 w-4 shrink-0 text-amber-600" />
                <span>
                  Atenção:{' '}
                  {missingInClass > 0
                    ? `${missingInClass} aluno(s) na escola sem leitura em sala`
                    : ''}
                  {missingInClass > 0 && sigaFailed > 0 ? ' • ' : ''}
                  {sigaFailed > 0 ? `${sigaFailed} falha(s) no SIGA` : ''}
                </span>
              </div>
            ) : (
              <div className="flex items-center gap-2.5 text-xs sm:text-sm font-medium text-emerald-900 bg-emerald-50/60 border border-emerald-200/70 rounded-xl px-3.5 py-2.5 sm:px-4 sm:py-3">
                <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
                <span>Chamada das salas e fila do SIGA em dia.</span>
              </div>
            )}
          </div>
        </Link>
      </div>

      {/* Atalhos Secundários */}
      <div className="space-y-3 pt-1 sm:pt-2">
        <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500">
          Gestão Acadêmica e Relatórios
        </h3>
        <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3 sm:gap-5">
          {secondaryShortcuts.map((item) => {
            const Icon = item.icon;
            return (
              <Link
                key={item.to}
                to={item.to}
                className="group flex items-center sm:items-start justify-between gap-3 sm:gap-4 rounded-2xl border border-slate-200/90 bg-white p-4 sm:p-6 shadow-2xs hover:shadow-md active:scale-[0.99] hover:border-slate-300 transition-all touch-manipulation"
              >
                <div className="flex items-center sm:items-start gap-3.5 sm:gap-4 min-w-0">
                  <div className="h-10 w-10 sm:h-11 sm:w-11 rounded-xl bg-slate-100 text-slate-700 group-hover:bg-emerald-50 group-hover:text-emerald-700 flex items-center justify-center shrink-0 transition-colors">
                    <Icon className="h-5 w-5" />
                  </div>
                  <div className="min-w-0">
                    <span className="block text-sm sm:text-base font-bold text-slate-900 group-hover:text-emerald-800 transition-colors">
                      {item.label}
                    </span>
                    <span className="block text-xs text-slate-500 mt-0.5 sm:mt-1 leading-relaxed">
                      {item.desc}
                    </span>
                  </div>
                </div>
                <ArrowRight className="h-4 w-4 text-slate-300 group-hover:text-emerald-700 group-hover:translate-x-0.5 transition-all shrink-0 sm:mt-1" />
              </Link>
            );
          })}
        </div>
      </div>
    </div>
  );
}
